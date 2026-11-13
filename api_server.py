"""SmartVoyage 的本地 Web 入口与 API。"""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from chat_service import AGENT_URLS, ChatService
from logger import logger
from memory import ConversationMemory, connect_memory_db
from session_store import SessionStore
from place_catalog import find_places
from place_geocoder import PlaceGeocoder
from travel_guide import query_city_guide


STATIC = Path(__file__).with_name("static")
AGENT_LABELS = {"WeatherQueryAssistant": "天气", "TicketAssistant": "票务", "TripAssistant": "行程", "GuideAssistant": "攻略"}


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    online_places: Literal[True, False] = False


class ProfileRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    profile: dict[
        Literal["departure_city", "train_seat_type", "flight_cabin_type"],
        Annotated[str, Field(min_length=1, max_length=200)],
    ] = Field(min_length=1, max_length=3)


class ClearRequest(BaseModel):
    confirm: Literal[True]


def sse(event, **data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def read_agent_card(client, name, address):
    info = {"name": name, "label": AGENT_LABELS[name], "online": False, "skills": []}
    try:
        response = await client.get(f"{address}/.well-known/agent.json")
        response.raise_for_status()
        card = response.json()
        if isinstance(card, dict) and card.get("name") == name:
            info.update(online=True, skills=card.get("skills") or [])
    except (httpx.HTTPError, ValueError):
        pass
    return info


def create_app(service=None, session_path=None, *, demo=False):
    @asynccontextmanager
    async def lifespan(app):
        if service is None:
            memory = ConversationMemory(connect=connect_memory_db)
            await asyncio.to_thread(memory.load)
            app.state.chat_service = ChatService(memory=memory)
        else:
            app.state.chat_service = service
        app.state.lock = asyncio.Lock()
        app.state.geocoder = PlaceGeocoder()
        path = session_path or (":memory:" if service is not None else Path(__file__).with_name("data") / "sessions.sqlite3")
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        app.state.sessions = SessionStore(path)
        if not app.state.sessions.list():
            app.state.sessions.create(app.state.chat_service.memory, "之前的对话" if app.state.chat_service.memory.short_term_messages else "新对话")
        app.state.default_session = app.state.sessions.list()[0]["id"]
        yield
        app.state.sessions.close()

    app = FastAPI(title="SmartVoyage API", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html")

    def load_session(session_id):
        sid = session_id or app.state.default_session
        try:
            data, memory = app.state.sessions.load(sid)
        except KeyError:
            raise HTTPException(404, "会话不存在")
        app.state.chat_service.memory = memory
        return sid, data, memory

    @app.get("/api/sessions")
    async def sessions():
        async with app.state.lock:
            return {"data": app.state.sessions.list()}

    @app.post("/api/sessions")
    async def new_session():
        async with app.state.lock:
            return {"id": app.state.sessions.create()}

    async def send_message(message, session_id, online_places, emit=None):
        async with app.state.lock:
            sid, data, memory = load_session(session_id)
            service = app.state.chat_service
            options = {}
            if online_places and not demo:
                options["online_places"] = True
            if emit is not None and not demo:
                options["emit"] = emit
            answer = await service.chat(message, **options)
            if online_places and not demo:
                places = await app.state.geocoder.resolve(answer, service.map_candidates)
            else:
                places = find_places(answer)
            reply = {"message": answer}
            assistant_entry = {"role": "assistant", "content": answer}
            if places:
                reply["places"] = assistant_entry["places"] = places
            elif service.is_guide_reply and not demo:
                reply["map_note"] = assistant_entry["map_note"] = "no_match" if online_places else "enable"
            data["messages"].extend([{"role": "user", "content": message}, assistant_entry])
            app.state.sessions.save(sid, data, memory)
            return reply

    @app.post("/api/chat")
    async def chat(request: ChatRequest):
        reply = await send_message(request.message, request.session_id, request.online_places)
        return {"status": "success", **reply}

    @app.post("/api/chat/stream")
    async def chat_stream(request: ChatRequest):
        async def events():
            queue = asyncio.Queue()

            def emit(event, message):
                queue.put_nowait(sse(event, message=message))

            async def produce():
                try:
                    reply = await send_message(request.message, request.session_id, request.online_places, emit=emit)
                    queue.put_nowait(sse("done", **reply))
                except Exception as exc:
                    logger.error("Web 对话失败：%s", type(exc).__name__)
                    emit("error", "处理失败，请稍后重试。")
                finally:
                    queue.put_nowait(None)

            yield sse("status", message="正在理解并查询你的请求…")
            worker = asyncio.create_task(produce())
            try:
                while (packet := await queue.get()) is not None:
                    yield packet
            finally:
                if not worker.done():
                    worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/memory")
    async def get_memory(session_id: str | None = None):
        async with app.state.lock:
            _, data, memory = load_session(session_id)
            # 打开历史回复时补上新收录的地点，保留原来保存的标点。
            messages = []
            for entry in data["messages"]:
                if entry["role"] == "assistant":
                    saved = {place["id"]: place for place in entry.get("places", [])}
                    matches = find_places(entry["content"])
                    if any(place["id"] not in saved for place in matches):
                        places = [saved.pop(place["id"], place) for place in matches]
                        entry = {**entry, "places": [*places, *saved.values()]}
                messages.append(entry)
            return {"status": "success", "data": {
                "messages": messages, "profile": dict(memory.user_profile),
                "query_count": len(memory.entity_history),
            }}

    @app.post("/api/memory/profile")
    async def update_profile(request: ProfileRequest, session_id: str | None = None):
        async with app.state.lock:
            sid, data, memory = load_session(session_id)
            memory.update_profile(request.profile)
            app.state.sessions.save(sid, data, memory)
            persisted = True
        return {"status": "success", "persisted": persisted}

    @app.post("/api/memory/clear")
    async def clear_memory(request: ClearRequest, session_id: str | None = None):
        async with app.state.lock:
            sid, data, memory = load_session(session_id)
            memory.clear()
            data["messages"] = []
            app.state.sessions.save(sid, data, memory)
            persisted = True
        return {"status": "success", "persisted": persisted}

    @app.get("/api/guide")
    def get_city_guide(city: str):
        return query_city_guide(city)

    @app.get("/api/agents")
    async def get_agents():
        if demo:
            return {"status": "success", "data": [], "demo": True}
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
            cards = await asyncio.gather(*(read_agent_card(client, name, url) for name, url in AGENT_URLS.items()))
        return {"status": "success", "data": cards}

    return app


app = create_app()

if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="使用固定样例，无需模型或外部服务")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.demo:
        from demo_mode import DemoChatService

        app = create_app(DemoChatService(), Path(__file__).with_name("data") / "demo_sessions.sqlite3", demo=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port)
