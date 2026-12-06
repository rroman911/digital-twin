"use strict";
(() => {
    const layers = document.getElementById("spaghetti-layers");
    const map = document.getElementById("spaghetti-map");
    if (!layers || !map) return;
    layers.hidden = false;
    layers.addEventListener("change", (event) => {
        if (event.target.name === "map_layer") map.dataset.layer = event.target.value;
    });
})();
