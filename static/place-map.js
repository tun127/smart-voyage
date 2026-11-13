"use strict";

const mapDialog = document.getElementById("map-dialog");
const largeMap = document.getElementById("large-map");
const mapEmpty = document.getElementById("map-empty");
const largeNotice = document.getElementById("large-map-notice");
const placeCards = new WeakMap();
let activePlaceMap = null;
let activeLargeMap = null;

function closePlaceMap() {
  if (!activePlaceMap) return;
  const { card, map } = activePlaceMap;
  activePlaceMap = null;
  map.remove();
  card.open = false;
}

function mountPlaceMap(canvas, places, notice) {
  if (!window.L) {
    notice.hidden = false;
    notice.textContent = "地图组件暂不可用，仍可使用地点链接。";
    return null;
  }
  notice.hidden = true;
  const map = L.map(canvas, { scrollWheelZoom: false });
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  });
  let tileFailed = false;
  tiles.on("loading", () => { tileFailed = false; });
  tiles.on("tileerror", () => { tileFailed = true; });
  tiles.on("load", () => {
    notice.hidden = !tileFailed;
    notice.textContent = "部分底图未能加载，标点仍可使用。";
  });
  tiles.addTo(map);

  const points = places.map(({ lat, lng }) => [lat, lng]);
  places.forEach((place, index) => {
    const title = document.createElement("span");
    title.textContent = `${index + 1}. ${place.name}`;
    L.marker(points[index], {
      title: place.name,
      icon: L.divIcon({
        className: "place-pin",
        html: String(index + 1),
        iconSize: [29, 29],
        iconAnchor: [14, 14],
        popupAnchor: [0, -14],
      }),
    }).bindPopup(title).addTo(map);
  });
  map.fitBounds(L.latLngBounds(points), { padding: [36, 36], maxZoom: 17 });
  return map;
}

function externalLink(url, title) {
  const link = document.createElement("a");
  link.href = url;
  link.textContent = title;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function placeLinks(places) {
  return places.map((place) => {
    const item = document.createElement("li");
    item.append(externalLink(
      `https://www.openstreetmap.org/?mlat=${place.lat}&mlon=${place.lng}#map=17/${place.lat}/${place.lng}`,
      place.name,
    ));
    return item;
  });
}

function openLargeMap(places = []) {
  if (!mapDialog.open) mapDialog.showModal();
  activeLargeMap?.remove();
  activeLargeMap = null;
  largeMap.hidden = places.length === 0;
  mapEmpty.hidden = places.length > 0;
  document.getElementById("large-map-list").replaceChildren(...placeLinks(places));
  largeNotice.hidden = true;
  if (places.length) activeLargeMap = mountPlaceMap(largeMap, places, largeNotice);
}

document.getElementById("open-map").addEventListener("click", () => {
  const cards = document.querySelectorAll("#messages .place-card");
  const latest = cards[cards.length - 1];
  openLargeMap(latest ? placeCards.get(latest) : []);
});
document.getElementById("close-map").addEventListener("click", () => mapDialog.close());
mapDialog.addEventListener("close", () => {
  activeLargeMap?.remove();
  activeLargeMap = null;
});

function appendPlaceMap(message, places = []) {
  if (!places.length) return;
  const card = document.createElement("details");
  card.className = "place-card";
  placeCards.set(card, places);
  const summary = document.createElement("summary");
  summary.textContent = `查看地点地图 · ${places.length} 处`;
  const canvas = document.createElement("div");
  canvas.className = "place-map";
  canvas.setAttribute("aria-label", "回复提到的地点地图");
  const list = document.createElement("ol");
  list.className = "place-list";
  list.append(...placeLinks(places));
  const notice = document.createElement("div");
  notice.className = "place-note";
  notice.hidden = true;
  notice.setAttribute("role", "status");
  const expand = document.createElement("button");
  expand.type = "button";
  expand.className = "map-action";
  expand.textContent = "查看大图";
  expand.addEventListener("click", () => openLargeMap(places));
  card.append(summary, canvas, list, notice, expand);
  message.append(card);

  card.addEventListener("toggle", () => {
    if (!card.open) {
      if (activePlaceMap?.card === card) closePlaceMap();
      return;
    }
    if (!card.isConnected || activePlaceMap?.card === card) return;
    closePlaceMap();
    const map = mountPlaceMap(canvas, places, notice);
    if (map) activePlaceMap = { card, map };
  });
}

const guideForm = document.getElementById("guide-form");
guideForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const city = document.getElementById("guide-city").value.trim();
  const button = guideForm.querySelector("button");
  const status = document.getElementById("guide-status");
  const results = document.getElementById("guide-results");
  if (!city || button.disabled) return;
  button.disabled = true;
  status.textContent = "正在查询维基导游…";
  results.replaceChildren();
  try {
    const response = await fetch(`/api/guide?city=${encodeURIComponent(city)}`);
    if (!response.ok) throw new Error();
    const guide = await response.json();
    if (guide.status !== "success") {
      status.textContent = guide.message;
      return;
    }
    status.textContent = "";
    const heading = document.createElement("h4");
    heading.textContent = `${guide.title} · 维基导游`;
    const intro = document.createElement("p");
    intro.textContent = guide.intro;
    const source = document.createElement("div");
    source.className = "guide-source";
    source.append(externalLink(guide.revision, "原文与作者历史"), " · ",
                  externalLink(guide.license, "CC BY-SA 4.0"), " · 内容有节选");
    results.append(heading, intro, source);
    if (guide.places.length) {
      const showGuidePlaces = document.createElement("button");
      showGuidePlaces.type = "button";
      showGuidePlaces.className = "map-action";
      showGuidePlaces.textContent = "在大图标出攻略地点";
      showGuidePlaces.addEventListener("click", () => {
        openLargeMap(guide.places);
        largeMap.scrollIntoView({ block: "nearest" });
      });
      results.append(showGuidePlaces);
    }
    for (const section of guide.sections) {
      const details = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = section.title;
      const excerpt = document.createElement("p");
      excerpt.textContent = section.excerpt;
      details.append(title, excerpt);
      results.append(details);
    }
  } catch {
    status.textContent = "暂时无法查询在线攻略，请稍后重试。";
  } finally {
    button.disabled = false;
  }
});
