"use strict";
(() => {
    const mobile = window.matchMedia("(max-width: 700px)");
    const steps = [0, 0.6, 1, 1.5, 2];
    const desktopZoom = [1, 1.16, 1.4, 1.8, 2.3];
    const states = new Map();
    const mounts = new Map();

    function fit(region, zoom) {
        const {viewport, svg, controls, status} = region;
        const bounds = svg.viewBox.baseVal;
        const relative = !mobile.matches && region.id !== "editor" ? desktopZoom[steps.indexOf(zoom)] : 1;
        const width = Math.max(viewport.clientWidth * relative, bounds.width * zoom);
        svg.style.setProperty("--map-width", width + "px");
        const percent = zoom ? Math.round(width / bounds.width * 100) : null;
        status.textContent = percent === null ? "Обзор" : percent + "%";
        controls.querySelector("[data-map-minus]").disabled = zoom === 0;
        controls.querySelector("[data-map-plus]").disabled = zoom === steps.at(-1);
        controls.querySelector("[data-map-fit]").disabled = zoom === 0;
    }

    function mount(host) {
        if (!host) return;
        const id = host.dataset.mapNavigation;
        const viewport = host.querySelector(".map-viewport"), svg = viewport?.querySelector("svg");
        const controls = host.querySelector(".map-tools");
        if (!svg || !controls) return;
        const status = controls.querySelector("[data-map-status]");
        const region = {id, viewport, svg, controls, status};
        const previous = mounts.get(id);
        if (previous?.viewport === viewport) return;
        const state = states.get(id) || {zoom: id === "editor" ? 1 : 0, x: 0, y: 0};
        states.set(id, state);
        mounts.set(id, region);
        fit(region, state.zoom);
        viewport.scrollLeft = state.x;
        viewport.scrollTop = state.y;
        viewport.addEventListener("scroll", () => remember(id), {passive: true});

        function change(zoom) {
            const relativeX = (viewport.scrollLeft + viewport.clientWidth / 2) / Math.max(1, svg.clientWidth);
            const relativeY = (viewport.scrollTop + viewport.clientHeight / 2) / Math.max(1, svg.clientHeight);
            state.zoom = zoom;
            fit(region, zoom);
            viewport.scrollLeft = zoom ? relativeX * svg.clientWidth - viewport.clientWidth / 2 : 0;
            viewport.scrollTop = zoom ? relativeY * svg.clientHeight - viewport.clientHeight / 2 : 0;
            remember(id);
        }

        controls.querySelector("[data-map-minus]").addEventListener("click", () => change(steps[Math.max(0, steps.indexOf(state.zoom) - 1)]));
        controls.querySelector("[data-map-plus]").addEventListener("click", () => change(steps[Math.min(steps.length - 1, steps.indexOf(state.zoom) + 1)]));
        controls.querySelector("[data-map-fit]").addEventListener("click", () => change(0));
    }

    function remember(id) {
        const state = states.get(id), region = mounts.get(id);
        if (!state || !region?.viewport.isConnected) return;
        state.x = region.viewport.scrollLeft;
        state.y = region.viewport.scrollTop;
    }

    function showEditorNode(element) {
        if (!mobile.matches || !element) return;
        const {viewport, svg} = mounts.get("editor") || {};
        if (!viewport || !svg.contains(element)) return;
        const a = viewport.getBoundingClientRect(), b = element.getBoundingClientRect();
        // Keep the viewport untouched for ordinary taps. Reveal only an offscreen picked/added node.
        if (b.left < a.left || b.right > a.right) viewport.scrollLeft += (b.left + b.right - a.left - a.right) / 2;
        if (b.top < a.top || b.bottom > a.bottom) viewport.scrollTop += (b.top + b.bottom - a.top - a.bottom) / 2;
        remember("editor");
    }

    const markup = (
        '<div class="map-tools" aria-label="Масштаб схемы">'
        + '<button type="button" data-map-minus aria-label="Уменьшить схему">−</button>'
        + '<output data-map-status aria-live="polite"></output>'
        + '<button type="button" data-map-plus aria-label="Увеличить схему">+</button>'
        + '<button type="button" data-map-fit>Вся схема</button>'
        + '</div>'
    );

    for (const host of document.querySelectorAll("[data-map-navigation]")) mount(host);
    window.addEventListener("resize", () => {
        for (const [id, region] of mounts) {
            if (region.viewport.isConnected) fit(region, states.get(id).zoom);
        }
    }, {passive:true});
    window.diagramNavigation = {mount, remember, showEditorNode, markup};
})();
