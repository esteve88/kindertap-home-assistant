const DOMAIN = "crescere_insieme";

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
        h1 { margin: 0; font-size: 20px; font-weight: 500; }
        main { max-width: 720px; margin: auto; padding: 20px; }
        form { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; }
        label { display: grid; gap: 5px; font-size: 14px; }
        input, select, button { font: inherit; color: var(--primary-text-color);
          background: var(--card-background-color); border: 1px solid var(--divider-color);
          border-radius: 6px; min-height: 42px; padding: 0 10px; }
        button { cursor: pointer; color: var(--text-primary-color, white);
          background: var(--primary-color); }
        button:disabled { opacity: .6; cursor: default; }
        section { margin: 14px 0; padding: 14px 16px; background: var(--card-background-color);
          border: 1px solid var(--divider-color); border-radius: 10px; white-space: pre-line; }
        h2 { margin: 0 0 8px; font-size: 17px; }
        ul { margin: 0; padding-left: 20px; }
        li + li { margin-top: 6px; }
        #message { color: var(--secondary-text-color); }
      </style>
      <header><ha-menu-button></ha-menu-button><h1>Kindertap Diary</h1></header>
      <main>
        <form>
          <label>Child<select name="child"></select></label>
          <label>Diary date<input name="day" type="date" required></label>
          <button type="submit">Load diary</button>
        </form>
        <p id="message" role="status" aria-live="polite"></p>
        <div id="diary"></div>
      </main>`;
    this.form = this.shadowRoot.querySelector("form");
    this.child = this.form.elements.namedItem("child");
    this.day = this.form.elements.namedItem("day");
    this.button = this.form.querySelector("button");
    this.message = this.shadowRoot.getElementById("message");
    this.diary = this.shadowRoot.getElementById("diary");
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
    this.button.disabled = !selected || this.loading;
    this.day.disabled = !selected || this.loading;
    this.child.disabled = !selected || this.loading;
    if (selected !== this.lastState) {
      // Preserve an in-progress date edit when today's data is refreshed.
      if (selected?.state !== this.lastState?.state || selected?.entity_id !== this.lastState?.entity_id) {
        this.day.value = /^\d{4}-\d{2}-\d{2}$/.test(selected?.state) ? selected.state : "";
      }
      this.lastState = selected;
      this.renderEntries(selected?.attributes.entries);
    }
    this.message.textContent = this.loading ? "Loading diary…" :
      this.error || (!selected ? "No diary is available. Check the Kindertap integration." :
        selected.attributes.entry_status === "no_entries" ? "No Kindertap entries for this date." :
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
