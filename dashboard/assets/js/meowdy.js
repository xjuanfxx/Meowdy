// Meowdy: shows the value of the volume and position sliders in a small bubble on hover.
$(function () {
    const $tip = $('<div class="meowdy-slider-tip"></div>').appendTo("body")

    function parseTime(text) {
        const parts = (text || "").trim().split(":").map(Number)
        if (parts.some(isNaN)) return 0
        return parts.reduce((total, part) => total * 60 + part, 0)
    }

    function formatTime(seconds) {
        seconds = Math.max(0, Math.round(seconds))
        const h = Math.floor(seconds / 3600)
        const m = Math.floor((seconds % 3600) / 60)
        const s = String(seconds % 60).padStart(2, "0")
        return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${String(m).padStart(2, "0")}:${s}`
    }

    // Where the thumb (or the mouse) is, as a fraction of the slider
    function fractionAt(el, clientX) {
        const rect = el.getBoundingClientRect()
        if (clientX === undefined) {
            const min = Number(el.min) || 0
            const max = Number(el.max) || 100
            return (Number(el.value) - min) / (max - min || 1)
        }
        return Math.min(1, Math.max(0, (clientX - rect.left) / rect.width))
    }

    function label(el, fraction) {
        if (el.id === "volume-bar") {
            const min = Number(el.min) || 0
            const max = Number(el.max) || 100
            const step = Number(el.step) || 1
            return `${Math.round((min + fraction * (max - min)) / step) * step}%`
        }
        return formatTime(fraction * parseTime($("#end-time").text()))
    }

    function show(el, clientX, followMouse) {
        if (el.disabled) return $tip.removeClass("show")
        const rect = el.getBoundingClientRect()
        // The volume bubble follows the thumb; the position bubble follows the mouse (preview)
        const fraction = fractionAt(el, followMouse ? clientX : undefined)
        $tip.text(label(el, fraction))
            .css({ left: rect.left + fraction * rect.width, top: rect.top })
            .addClass("show")
    }

    $(document)
        .on("mousemove", "#volume-bar, #position-bar", function (e) {
            const dragging = e.buttons === 1
            show(this, e.clientX, this.id === "position-bar" && !dragging)
        })
        .on("input", "#volume-bar, #position-bar", function () {
            show(this)
        })
        .on("mouseleave touchend", "#volume-bar, #position-bar", function () {
            $tip.removeClass("show")
        })
        .on("touchstart touchmove", "#volume-bar, #position-bar", function () {
            show(this)
        })
})
