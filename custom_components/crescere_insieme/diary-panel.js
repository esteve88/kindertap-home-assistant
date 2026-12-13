const DOMAIN = "crescere_insieme";
const PHOTO_PATH = "/api/crescere_insieme/photos";

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function timeRange(entry) {
  return [entry.start, entry.end].filter(Boolean).join("–");
}

function details(...parts) {
  return parts.filter(Boolean).join(" · ");
}

class KindertapDiaryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; min-height: 100%; color: var(--primary-text-color); }
        header { display: flex; align-items: center; gap: 12px; min-height: 56px;
          padding: 0 16px; background: var(--app-header-background-color);
          color: var(--app-header-text-color); }
        .brand { width: 36px; height: 36px; object-fit: contain; }
        h1 { margin: 0; font-size: 20px; font-weight: 500; }
        main { max-width: 720px; margin: auto; padding: 20px; }
        form { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; }
        label { display: grid; gap: 5px; font-size: 14px; }
        input, select, button { font: inherit; color: var(--primary-text-color);
          background: var(--card-background-color); border: 1px solid var(--divider-color);
          border-radius: 6px; min-height: 42px; padding: 0 10px; }
        button { cursor: pointer; touch-action: manipulation; color: var(--text-primary-color, white);
          background: var(--primary-color); }
        button:disabled { opacity: .6; cursor: default; }
        section { margin: 14px 0; padding: 14px 16px; background: var(--card-background-color);
          border: 1px solid var(--divider-color); border-radius: 10px; white-space: pre-line; }
        h2 { margin: 0 0 8px; font-size: 17px; }
        ul { margin: 0; padding-left: 20px; }
        li + li { margin-top: 6px; }
        #message, #gallery-status { color: var(--secondary-text-color); }
        #gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 8px; }
        .thumbnail { display: grid; min-width: 0; gap: 5px; padding: 5px; text-align: center;
          background: var(--card-background-color); color: var(--primary-text-color); }
        .thumbnail img { width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 4px; }
        dialog { max-width: min(840px, 90vw); max-height: 90vh; padding: 12px;
          border: 1px solid var(--divider-color); border-radius: 10px;
          background: var(--card-background-color); color: var(--primary-text-color); }
        dialog::backdrop { background: rgb(0 0 0 / 65%); }
        dialog img { display: block; width: 100%; height: 100%; object-fit: contain; }
        dialog img[hidden] { display: none; }
        .photo-stage { width: min(720px, 84vw); height: min(65vh, 620px); touch-action: pan-y pinch-zoom; }
        .photo-stage img { user-select: none; -webkit-user-drag: none; }
        .photo-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-top: 8px; }
      </style>
      <header>
        <ha-menu-button></ha-menu-button>
        <img class="brand" src="/kindertap-diary/crescere-insieme.png" alt="Crescere Insieme">
        <h1>Kindertap Diary</h1>
      </header>
      <main>
        <form>
          <label>Child<select name="child"></select></label>
          <label>Diary date<input name="day" type="date" required></label>
          <button type="submit" hidden>Retry diary</button>
        </form>
        <p id="message" role="status" aria-live="polite"></p>
        <h2>Photos</h2>
        <p id="gallery-status" role="status" aria-live="polite"></p>
        <div id="gallery"></div>
        <div id="diary"></div>
        <dialog aria-label="Photo preview">
          <div class="photo-stage">
            <img alt="Full-size nursery photo" draggable="false">
            <p id="preview-status" role="status"></p>
          </div>
          <div class="photo-actions">
            <button type="button" id="previous-photo" aria-label="Previous photo">Previous</button>
            <span id="photo-position" aria-live="polite"></span>
            <button type="button" id="next-photo" aria-label="Next photo">Next</button>
            <button type="button" id="close-preview">Close</button>
          </div>
        </dialog>
      </main>`;
    this.form = this.shadowRoot.querySelector("form");
    this.child = this.form.elements.namedItem("child");
    this.day = this.form.elements.namedItem("day");
    this.button = this.form.querySelector("button");
    this.message = this.shadowRoot.getElementById("message");
    this.diary = this.shadowRoot.getElementById("diary");
    this.gallery = this.shadowRoot.getElementById("gallery");
    this.galleryStatus = this.shadowRoot.getElementById("gallery-status");
    this.galleryUrls = new Set();
    this.dialog = this.shadowRoot.querySelector("dialog");
    this.fullPhoto = this.dialog.querySelector("img");
    this.previewStatus = this.shadowRoot.getElementById("preview-status");
    this.previous = this.shadowRoot.getElementById("previous-photo");
    this.next = this.shadowRoot.getElementById("next-photo");
    this.position = this.shadowRoot.getElementById("photo-position");
    this.previous.addEventListener("click", () => this.movePhoto(-1));
    this.next.addEventListener("click", () => this.movePhoto(1));
    this.dialog.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      this.movePhoto(event.key === "ArrowLeft" ? -1 : 1);
    });
    this.enablePhotoSwipe(this.dialog.querySelector(".photo-stage"));
    this.shadowRoot.getElementById("close-preview").addEventListener("click", () => this.dialog.close());
    this.dialog.addEventListener("close", () => {
      if (!this.dialog.open) this.clearPreview();
    });
    this.day.addEventListener("change", () => {
      this.error = "";
      if (this.day.value) {
        this.loadDiary();
      } else {
        this.sync();
      }
    });
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.loadDiary();
    });
    this.child.addEventListener("change", () => {
      this.error = "";
      this.lastState = undefined;
      this.sync();
    });
  }

  set hass(value) {
    this.homeAssistant = value;
    this.shadowRoot.querySelector("ha-menu-button").hass = value;
    this.sync();
  }

  set narrow(value) {
    this.shadowRoot.querySelector("ha-menu-button").narrow = value;
  }

  sync() {
    const states = this.homeAssistant?.states ?? {};
    const children = Object.values(states).filter(({ attributes, entity_id: id }) =>
      id.startsWith("sensor.") && attributes.child_id && attributes.child_name &&
      Object.hasOwn(attributes, "entry_status"));

    const options = children.map((state) => [state.entity_id, state.attributes.child_name]);
    const optionsKey = JSON.stringify(options);
    if (optionsKey !== this.optionsKey) {
      this.optionsKey = optionsKey;
      const previous = this.child.value;
      this.child.replaceChildren(...options.map(([id, name]) => new Option(name, id)));
      if (options.some(([id]) => id === previous)) this.child.value = previous;
    }
    const selected = states[this.child.value];
    if (selected !== this.lastState) {
      // Preserve an in-progress date edit when today's data is refreshed.
      if (selected?.entity_id !== this.lastState?.entity_id ||
          (!this.loading && selected?.state !== this.lastState?.state)) {
        this.day.value = /^\d{4}-\d{2}-\d{2}$/.test(selected?.state) ? selected.state : "";
      }
      this.lastState = selected;
    }
    const day = this.day.value;
    const displayed = day && selected?.state === day ? selected : undefined;
    if (displayed !== this.lastRenderedDiary) {
      this.lastRenderedDiary = displayed;
      this.renderEntries(displayed?.attributes.entries);
    }
    this.button.hidden = !this.error;
    this.button.disabled = !selected || !day || this.loading;
    this.day.disabled = !selected || this.loading;
    this.child.disabled = !selected || this.loading;
    if (this.isConnected) this.syncGallery();
    this.message.textContent = this.loading ? "Loading diary…" :
      this.error || (!selected ? "No diary is available. Check the Kindertap integration." :
        !day ? "Choose a diary date." : !displayed ? "Loading diary…" :
          displayed.attributes.entry_status === "no_entries" ? "No Kindertap entries for this date." :
          `Showing diary for ${selected.state}`);
  }

  async loadDiary() {
    if (this.loading || !this.lastState || !this.day.value) return;
    this.loading = true;
    this.error = "";
    this.sync();
    try {
      await this.homeAssistant.callService(DOMAIN, "select_diary_date", {
        child_id: this.lastState.attributes.child_id,
        date: this.day.value,
      });
    } catch (error) {
      this.error = error?.message || "Could not load the diary for that date.";
    } finally {
      this.loading = false;
      this.sync();
    }
  }

  connectedCallback() {
    this.sync();
  }

  disconnectedCallback() {
    this.clearGallery();
    this.clearPreview();
    this.galleryKey = undefined;
  }

  photoParams(mode, selection = this.gallerySelection, photoId) {
    const params = new URLSearchParams({ mode, child_id: selection.childId, date: selection.day });
    if (photoId !== undefined) params.set("photo_id", photoId);
    return `${PHOTO_PATH}?${params}`;
  }

  syncGallery() {
    const childId = this.lastState?.attributes.child_id;
    const day = this.day.value;
    const key = childId && day ? JSON.stringify([childId, day]) : "";
    if (key === this.galleryKey) return;
    this.galleryKey = key;
    this.clearGallery();
    if (this.dialog.open) this.dialog.close();
    if (!key) {
      this.galleryStatus.textContent = "";
      return;
    }
    this.gallerySelection = { childId, day };
    this.galleryRequest = new AbortController();
    this.loadGallery(this.gallerySelection, this.galleryRequest.signal);
  }

  clearGallery() {
    this.galleryRequest?.abort();
    this.thumbnailObserver?.disconnect();
    for (const url of this.galleryUrls) URL.revokeObjectURL(url);
    this.galleryUrls.clear();
    this.gallery.replaceChildren();
  }

  async loadGallery(selection, signal) {
    this.galleryStatus.textContent = "Loading photos…";
    try {
      const response = await this.homeAssistant.fetchWithAuth(this.photoParams("gallery", selection), { signal });
      if (!response.ok) throw new Error(await response.text());
      const photos = await response.json();
      if (signal.aborted) return;
      this.galleryStatus.textContent = photos.length ? "" : "No photos for this date.";
      const images = new Map();
      this.thumbnailObserver = new IntersectionObserver((entries, observer) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          observer.unobserve(entry.target);
          this.loadThumbnail(entry.target, images.get(entry.target), selection, signal);
        }
      }, { rootMargin: "200px" });
      for (const [index, photo] of photos.entries()) {
        const time = this.photoTime(photo.date);
        const tile = element("button", "");
        tile.type = "button";
        tile.className = "thumbnail";
        const image = element("img", "");
        image.alt = time ? `Photo at ${time}` : "Nursery photo";
        tile.append(image, element("span", time || "Time unavailable"));
        tile.addEventListener("click", () => this.openPreview(selection, photos, index));
        this.gallery.append(tile);
        images.set(image, photo.id);
        this.thumbnailObserver.observe(image);
      }
    } catch (error) {
      if (!signal.aborted) this.galleryStatus.textContent = error.message || "Could not load photos.";
    }
  }

  photoTime(date) {
    if (typeof date !== "string" && typeof date !== "number") return "";
    const localClock = typeof date === "string" && date.match(/(?:T| )(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?$/);
    if (localClock) return localClock[1];
    if (typeof date === "string" && !/[T ]\d{2}:\d{2}/.test(date)) return "";
    const instant = new Date(typeof date === "number" && date < 1e12 ? date * 1000 : date);
    if (!Number.isFinite(instant.getTime())) return "";
    return new Intl.DateTimeFormat(undefined, {
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
      timeZone: this.homeAssistant.config?.time_zone,
    }).format(instant);
  }

  async loadThumbnail(image, photoId, selection, signal) {
    try {
      const response = await this.homeAssistant.fetchWithAuth(
        this.photoParams("thumbnail", selection, photoId), { signal }
      );
      if (!response.ok) throw new Error("Thumbnail unavailable");
      const blob = await response.blob();
      if (signal.aborted) return;
      const url = URL.createObjectURL(blob);
      this.galleryUrls.add(url);
      image.src = url;
    } catch {
      if (!signal.aborted) image.alt = "Thumbnail unavailable. Open photo.";
    }
  }

  clearPreview() {
    this.activePhoto = undefined;
    this.previewRequest?.abort();
    if (this.previewUrl) URL.revokeObjectURL(this.previewUrl);
    this.previewUrl = undefined;
    this.fullPhoto.removeAttribute("src");
    this.fullPhoto.hidden = true;
  }

  enablePhotoSwipe(stage) {
    let start;
    stage.addEventListener("pointerdown", (event) => {
      if (event.pointerType !== "touch" || !event.isPrimary) return;
      start = { id: event.pointerId, x: event.clientX, y: event.clientY };
    });
    stage.addEventListener("pointercancel", () => { start = undefined; });
    stage.addEventListener("pointerup", (event) => {
      if (event.pointerId !== start?.id) return;
      const dx = event.clientX - start.x;
      const dy = event.clientY - start.y;
      start = undefined;
      if (Math.abs(dx) >= 45 && Math.abs(dx) > Math.abs(dy) * 1.4) {
        this.movePhoto(dx < 0 ? 1 : -1);
      }
    });
  }

  movePhoto(offset) {
    if (!this.dialog.open || !this.activePhoto) return;
    const { selection, photos, index } = this.activePhoto;
    const target = index + offset;
    if (target >= 0 && target < photos.length) this.openPreview(selection, photos, target);
  }

  async openPreview(selection, photos, index) {
    this.clearPreview();
    this.activePhoto = { selection, photos, index };
    const photo = photos[index];
    this.previewRequest = new AbortController();
    const { signal } = this.previewRequest;
    const time = this.photoTime(photo.date);
    this.position.textContent = details(`${index + 1} of ${photos.length}`, time);
    this.previous.disabled = index === 0;
    this.next.disabled = index === photos.length - 1;
    this.previewStatus.textContent = "Loading photo…";
    if (!this.dialog.open) this.dialog.showModal();
    try {
      const response = await this.homeAssistant.fetchWithAuth(
        this.photoParams("preview", selection, photo.id), { signal }
      );
      if (!response.ok) throw new Error(await response.text());
      const blob = await response.blob();
      if (signal.aborted) return;
      this.previewUrl = URL.createObjectURL(blob);
      this.fullPhoto.src = this.previewUrl;
      this.fullPhoto.hidden = false;
      this.previewStatus.textContent = "";
    } catch (error) {
      if (!signal.aborted) this.previewStatus.textContent = error.message || "Could not open photo.";
    }
  }

  renderEntries(entries) {
    this.diary.replaceChildren();
    if (!entries) return;

    const show = (title, items) => {
      const visible = items.filter(Boolean);
      if (!visible.length) return;
      const card = element("section", "");
      const list = element("ul", "");
      list.append(...visible.map((text) => element("li", text)));
      card.append(element("h2", title), list);
      this.diary.append(card);
    };

    const attendance = entries.attendance ?? [{ arrival: entries.arrival, departure: entries.departure }];
    show("Attendance", attendance.map(({ arrival, departure }) =>
      details(arrival && `Arrival ${arrival}`, departure && `Departure ${departure}`)));

    for (const [key, title] of [["snacks", "Snacks"], ["lunch", "Lunch"], ["dinner", "Dinner"]]) {
      show(title, (entries[key] ?? []).map((meal) => [
        details(timeRange(meal), meal.period, meal.note, meal.child_note),
        ...(meal.items ?? [meal]).map(({ food, amount }) => details(food, amount)),
      ].filter(Boolean).join("\n")));
    }
    show("Activities", (entries.activities ?? []).map((activity) =>
      typeof activity === "string" ? activity : details(activity.name, timeRange(activity), activity.note, activity.child_note)));
    show("Naps", (entries.naps ?? []).map((nap) => details(timeRange(nap), nap.note, nap.child_note)));
    show("Diaper changes", (entries.diaper_changes ?? []).map((change) =>
      details(change.start ?? change.time, change.type, change.amount, change.note, change.child_note)));
    show("Communications", (entries.communications ?? []).map((notice) =>
      typeof notice === "string" ? notice : details(notice.note, notice.child_note)));
    show("Other observations", [
      typeof entries.health === "string" ? entries.health : "",
      ...(entries.other ?? []).map((entry) => details(entry.name ?? entry.type, entry.note, entry.child_note)),
    ]);
  }
}

if (!customElements.get("kindertap-diary-panel")) {
  customElements.define("kindertap-diary-panel", KindertapDiaryPanel);
}
