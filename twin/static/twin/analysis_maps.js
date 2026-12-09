"use strict";
(() => {
    const section = document.getElementById("congestion");
    for (const button of section?.querySelectorAll("[data-congestion-focus]") || []) {
        const node = section.querySelector(`[data-map-node="${button.dataset.congestionFocus}"]`);
        if (!node) continue;
        button.hidden = false;
        button.addEventListener("click", () => {
            const viewport = section.querySelector(".map-viewport");
            if (!viewport) return;
            section.querySelector(".node-focused")?.classList.remove("node-focused");
            node.classList.add("node-focused");
            viewport.scrollIntoView({block: "center"});
            let target = node.getBoundingClientRect();
            const zoom = section.querySelector("[data-map-plus]");
            if (target.width < 70 && zoom && zoom.getBoundingClientRect().width) {
                for (let i = 0; i < 4 && !zoom.disabled && target.width < 70; i++) {
                    zoom.click();
                    target = node.getBoundingClientRect();
                }
            }
            const frame = viewport.getBoundingClientRect();
            viewport.scrollLeft += (target.left + target.right - frame.left - frame.right) / 2;
            viewport.scrollTop += (target.top + target.bottom - frame.top - frame.bottom) / 2;
            viewport.focus({preventScroll: true});
            viewport.setAttribute("aria-label", `Карта узких мест. ${node.querySelector("title").textContent}`);
        });
    }

    const controls = document.getElementById("spaghetti-controls");
    const map = document.getElementById("spaghetti-map");
    const payload = document.getElementById("spaghetti-trace-data");
    const overlay = map?.querySelector("[data-trace-highlight]");
    if (!controls || !map || !payload) return;
    const {workers, routes, legs} = JSON.parse(payload.textContent);
    const worker = document.getElementById("spaghetti-worker");
    const toggle = document.getElementById("spaghetti-toggle-trace");
    const step = document.getElementById("spaghetti-trace-step");
    const range = document.getElementById("spaghetti-step-range");
    const previous = step.querySelector("[data-trace-prev]");
    const next = step.querySelector("[data-trace-next]");
    const label = document.getElementById("spaghetti-step-line");
    const filterCount = document.getElementById("spaghetti-filter-count");
    const paths = [...map.querySelectorAll("[data-leg-route]")].map(node => ({
        index: Number(node.dataset.legRoute), node, line: node.querySelector(".leg-path"), title: node.querySelector("title"),
    }));
    const format = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2});
    const number = value => format.format(value);
    let list = [];
    let highlighted = null;
    let highlight = null;

    function updateStep() {
        if (highlighted) highlighted.classList.remove("leg-current");
        highlight?.remove();
        highlight = null;
        highlighted = null;
        if (step.hidden || !list.length) return;
        const i = Number(range.value) - 1;
        const [routeId, workerId, time] = list[i];
        const [src, dst, loaded, meters] = routes[routeId];
        highlighted = map.querySelector(`[data-leg-route="${routeId}"]`);
        if (highlighted) {
            highlighted.classList.add("leg-current");
            // Draw the selected path after overlapping lines, without shifting any coordinates.
            highlight = highlighted.cloneNode(true);
            highlight.removeAttribute("data-leg-route");
            highlight.setAttribute("aria-hidden", "true");
            overlay.appendChild(highlight);
        }
        const noLine = highlighted ? "" : " Линии на плане нет: точки совпадают.";
        const timeLabel = time == null ? "" : ` · финиш на ${number(time)} с`;
        label.textContent = `${i + 1} из ${list.length}. ${workers[workerId]}: ${src} → ${dst} · ${loaded ? "с грузом" : "без груза"} · ${number(meters)} м${timeLabel}.${noLine}`;
        previous.disabled = i === 0;
        next.disabled = i === list.length - 1;
    }

    function refresh() {
        const layer = controls.querySelector('[name="map_layer"]:checked').value;
        const person = worker.value;
        const counts = Array(routes.length).fill(0);
        let meters = 0;
        let peak = 1;
        list = legs.filter(([routeId, workerId]) => {
            const route = routes[routeId];
            if (person !== "all" && Number(person) !== workerId) return false;
            if (layer !== "all" && (layer === "loaded") !== route[2]) return false;
            peak = Math.max(peak, ++counts[routeId]);
            meters += route[3];
            return true;
        });
        for (const {index, node, line, title} of paths) {
            node.classList.toggle("leg-filtered", !counts[index]);
            const [src, dst, loaded, length] = routes[index];
            line.setAttribute("stroke-width", 1.7 + 4.3 * Math.sqrt(counts[index] / peak) + (loaded ? 2 : 0));
            title.textContent = `${src} → ${dst} · ${loaded ? "с грузом" : "без груза"} · проходов: ${counts[index]}, ${number(counts[index] * length)} м`;
        }
        filterCount.textContent = list.length ? `Показано участков: ${list.length} · ${number(meters)} м` : "У этого логиста нет завершённых участков с таким фильтром.";
        toggle.disabled = list.length === 0;
        if (!list.length) {
            step.hidden = true;
            toggle.setAttribute("aria-expanded", "false");
            toggle.textContent = "Пройти маршрут по шагам";
        }
        range.max = Math.max(1, list.length);
        range.value = 1;
        map.classList.toggle("show-current-leg", !step.hidden);
        updateStep();
    }

    controls.hidden = false;
    controls.addEventListener("change", (event) => {
        if (event.target === worker || event.target.name === "map_layer") refresh();
    });
    toggle.addEventListener("click", () => {
        step.hidden = !step.hidden;
        toggle.setAttribute("aria-expanded", String(!step.hidden));
        toggle.textContent = step.hidden ? "Пройти маршрут по шагам" : "Вернуться к обзору";
        if (!step.hidden && worker.value === "all" && workers.length) {
            worker.value = String(list[0]?.[1] ?? 0);
            refresh();
        }
        map.classList.toggle("show-current-leg", !step.hidden);
        updateStep();
    });
    range.addEventListener("input", updateStep);
    previous.addEventListener("click", () => { range.stepDown(); updateStep(); });
    next.addEventListener("click", () => { range.stepUp(); updateStep(); });
    refresh();
})();
