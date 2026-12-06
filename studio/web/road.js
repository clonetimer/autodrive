/* Shared canvas for recorded MetaDrive roads and legacy world-coordinate tracks. */
const R1Road = (() => {
    const palette = {
        ground: "#172631", lane: "#56636c", sidewalk: "#30404a", crossing: "#76858e",
        marking: "#edf1f2", center: "#f3c780", self: "#6cc8f5", traffic: "#f5bb74",
        route: "#81d3be", event: "#ff918b", context: "#9cabb4",
    };
    const mapBounds = new WeakMap();

    function surface(canvas, background) {
        const w = canvas.clientWidth;
        const h = canvas.clientHeight;
        if (!w || !h) return null;
        const ratio = Math.min(devicePixelRatio || 1, 3);
        const width = Math.round(w * ratio), height = Math.round(h * ratio);
        if (canvas.width !== width || canvas.height !== height) {
            canvas.width = width;
            canvas.height = height;
        }
        const c = canvas.getContext("2d");
        c.setTransform(width / w, 0, 0, height / h, 0, 0);
        c.fillStyle = background;
        c.fillRect(0, 0, w, h);
        return {c, w, h};
    }

    function line(c, points, color, width, dash = []) {
        if (points.length < 2) return;
        c.beginPath();
        c.moveTo(...points[0]);
        for (let i = 1; i < points.length; i++) c.lineTo(...points[i]);
        c.strokeStyle = color;
        c.lineWidth = width;
        c.lineJoin = c.lineCap = "round";
        c.setLineDash(dash);
        c.stroke();
        c.setLineDash([]);
    }

    function ring(c, [x, y], radius, color) {
        c.beginPath();
        c.arc(x, y, radius, 0, 2 * Math.PI);
        c.strokeStyle = color;
        c.lineWidth = 2;
        c.stroke();
    }

    function worldBounds(points) {
        let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
        for (const [x, y] of points) {
            xMin = Math.min(xMin, x);
            xMax = Math.max(xMax, x);
            yMin = Math.min(yMin, y);
            yMax = Math.max(yMax, y);
        }
        return [xMin, xMax, yMin, yMax];
    }

    function fitted(w, h, [xMin, xMax, yMin, yMax], margin) {
        return [
            (xMin + xMax) / 2,
            (yMin + yMax) / 2,
            Math.min((w - 2 * margin) / Math.max(1, xMax - xMin), (h - 2 * margin) / Math.max(1, yMax - yMin)),
        ];
    }

    function project(w, h, cx, cy, scale) {
        return ([x, y]) => [w / 2 + (x - cx) * scale, h / 2 - (y - cy) * scale];
    }

    function scaleBar(c, h, scale) {
        const world = 68 / scale;
        const base = 10 ** Math.floor(Math.log10(world));
        const unit = (world / base >= 5 ? 5 : world / base >= 2 ? 2 : 1) * base;
        const end = 16 + unit * scale;
        c.fillStyle = "rgba(9, 20, 29, 0.88)";
        c.fillRect(8, h - 38, Math.max(62, end), 30);
        line(c, [[16, h - 12], [end, h - 12]], palette.marking, 1.5);
        c.fillStyle = palette.marking;
        c.font = "11px system-ui, sans-serif";
        c.fillText(unit + " m", 16, h - 19);
    }

    function car(c, xy, vehicle, scale, own) {
        const position = xy([vehicle.x, vehicle.y]);
        const length = vehicle.length * scale;
        const width = vehicle.width * scale;
        const color = own ? palette.self : palette.traffic;
        if (length < 5) ring(c, position, own ? 6 : 3, color);
        c.save();
        c.translate(...position);
        c.rotate(-vehicle.yaw);
        c.fillStyle = color;
        c.strokeStyle = "#0a1720";
        c.lineWidth = 1;
        c.fillRect(-length / 2, -width / 2, length, width);
        c.strokeRect(-length / 2, -width / 2, length, width);
        c.fillStyle = "#f6fafb";
        c.fillRect(length * .13, -width * .35, length * .19, width * .7);
        c.restore();
    }

    function drawScene(canvas, map, frame, trail, follow) {
        const view = surface(canvas, palette.ground);
        if (!view) return;
        const {c, w, h} = view;
        const features = map.features;
        const ego = frame.ego;
        const worldWidth = w < 450 ? 58 : 102;
        let camera = [ego.x, ego.y, Math.min(w / worldWidth, h / (w < 450 ? 38 : 58))];
        if (!follow) {
            if (!mapBounds.has(map)) {
                mapBounds.set(map, worldBounds(features.flatMap(item => item.polygon || item.polyline)));
            }
            const bounds = mapBounds.get(map);
            if (bounds.every(Number.isFinite)) camera = fitted(w, h, bounds, 18);
        }
        const scale = camera[2];
        const xy = project(w, h, ...camera);
        for (const [kind, fill] of [["sidewalk", palette.sidewalk], ["lane", palette.lane], ["crosswalk", palette.crossing]]) {
            for (const feature of features) {
                if (feature.kind !== kind || feature.polygon.length < 3) continue;
                const points = feature.polygon.map(xy);
                c.beginPath();
                c.moveTo(...points[0]);
                for (const point of points.slice(1)) c.lineTo(...point);
                c.closePath();
                c.fillStyle = fill;
                c.fill();
            }
        }
        for (const feature of features) {
            if (feature.kind !== "marking" && feature.kind !== "boundary") continue;
            line(c, feature.polyline.map(xy), feature.yellow ? palette.center : palette.marking,
                Math.max(.7, .12 * scale), feature.broken ? [5, 4] : []);
        }
        line(c, frame.route.map(xy), palette.route, 1.5, [5, 5]);
        line(c, trail.map(xy), palette.self, 2.2);
        for (const vehicle of frame.traffic) car(c, xy, vehicle, scale, false);
        car(c, xy, ego, scale, true);
        if (frame.collision || frame.out_of_road) {
            ring(c, xy([ego.x, ego.y]), Math.max(10, 3 * scale), palette.event);
        }
        scaleBar(c, h, scale);
    }

    function drawPath(canvas, frames, at) {
        const view = surface(canvas, palette.ground);
        if (!view) return;
        const {c, w, h} = view;
        const points = frames.map(frame => [frame.x, frame.y]);
        const camera = fitted(w, h, worldBounds(points), 22);
        const xy = project(w, h, ...camera);
        const track = points.map(xy);
        line(c, track, palette.context, 2);
        line(c, track.slice(0, at + 1), palette.self, 2.5);
        for (const endpoint of [track[0], track.at(-1)]) ring(c, endpoint, 3, palette.context);
        frames.forEach((frame, index) => {
            if (frame.collision || frame.out_of_road) ring(c, track[index], 4, palette.event);
        });
        const frame = frames[at];
        c.save();
        c.translate(...track[at]);
        c.rotate(-frame.yaw);
        c.beginPath();
        c.moveTo(8, 0);
        c.lineTo(-5, -5);
        c.lineTo(-5, 5);
        c.closePath();
        c.fillStyle = palette.self;
        c.fill();
        c.restore();
        if (frame.collision || frame.out_of_road) ring(c, track[at], 11, palette.event);
        scaleBar(c, h, camera[2]);
    }

    return { drawScene, drawPath, line, surface, palette };
})();
