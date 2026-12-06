/* Replay shows the exact archived frame on the map, charts and export. */
const R1Replay = (() => {
    const $ = id => document.getElementById(id);
    const chartIds = ["speedCanvas", "controlCanvas"];
    const insets = {left: 34, right: 14, top: 12, bottom: 26};
    let selected = null, data = null, episode = null, at = 0, timer = null, epoch = 0;
    let loading = null, firstFailure = -1, events = [], peakSpeed = 1;
    let follow = true;

    function stop() {
        if (timer !== null) clearInterval(timer);
        timer = null;
        $("replayPlay").textContent = "播放";
    }

    function clear() {
        epoch++;
        selected = data = episode = loading = null;
        at = 0;
        stop();
        $("replay").hidden = true;
        $("replayBody").hidden = $("replayPicker").hidden = $("replayExportDetails").hidden = true;
        $("sceneView").hidden = true;
        $("replayExportDetails").open = false;
        $("replaySeed").replaceChildren();
        $("additionalEvents").replaceChildren();
        $("replayEvent").textContent = "";
        $("trafficCount").textContent = "";
        $("failureNav").hidden = true;
        $("failureBefore").disabled = $("failureJump").disabled = true;
        delete $("egoCanvas").dataset.actorCount;
        delete $("egoCanvas").dataset.mapFeatures;
        $("replaySlider").value = $("replaySlider").max = "0";
        $("replayTime").textContent = "—";
        updateExport();
    }

    async function load(id) {
        if (selected === id) return loading;
        clear();
        selected = id;
        const revision = epoch;
        loading = (async () => {
            try {
                const response = await fetch("/api/replay/" + id);
                const archive = await response.json();
                if (revision !== epoch) return;
                if (!response.ok) throw Error(archive.error || "无法读取回放");
                data = archive;
                $("sceneView").hidden = !data.map_geometry_available;
                $("sceneNote").textContent = data.map_geometry_available
                    ? "MetaDrive 道路与车辆归档"
                    : "旧版归档仅含自车轨迹，无道路/邻车几何";
                $("replayLegend").children[1].hidden = $("replayLegend").children[2].hidden = !data.map_geometry_available;
                $("legacyTrack").hidden = data.map_geometry_available;
                const picker = $("replaySeed");
                for (const item of data.episodes) {
                    const outcome = item.frames.at(-1);
                    const name = outcomeData(outcome).map(e => e.label).join("、");
                    const label = name ? item.seed + " · " + name : String(item.seed);
                    picker.add(new Option(label, item.seed));
                }
                $("replay").hidden = $("replayBody").hidden = $("replayPicker").hidden = $("replayExportDetails").hidden = false;
                choose(picker.value);
            } catch (error) {
                if (revision === epoch) {
                    $("replay").hidden = false;
                    $("sceneNote").textContent = error.message;
                }
            } finally {
                if (revision === epoch) loading = null;
            }
        })();
        return loading;
    }

    function outcomeData(frame) {
        const values = [
            ["collision", "碰撞", "collision"], ["out_of_road", "驶离道路", "offroad"],
            ["success", "到达目标", "success"], ["truncated", "回合超时", "timeout"],
        ];
        return values.filter(([flag]) => frame[flag]).map(([, label, kind]) => ({label, kind}));
    }

    function choose(seed) {
        stop();
        episode = data?.episodes.find(e => String(e.seed) === seed) ?? null;
        at = 0;
        if (!episode) {
            updateExport();
            return;
        }
        const frames = episode.frames;
        firstFailure = frames.findIndex(f => f.collision || f.out_of_road);
        const recordedPeak = Math.max(0, ...frames.map(f => f.speed));
        peakSpeed = Math.max(2, 2 * Math.ceil(recordedPeak / 2));
        const last = frames.at(-1).step;
        $("replayExportStart").max = $("replayExportEnd").max = String(last);
        $("replayExportStart").value = "1";
        $("replayExportEnd").value = String(last);
        $("replaySlider").max = String(frames.length - 1);
        $("failureNav").hidden = firstFailure < 0;
        $("failureBefore").disabled = $("failureJump").disabled = firstFailure < 0;
        if (firstFailure >= 0) {
            const failure = frames[firstFailure];
            const {label, kind} = outcomeData(failure)[0];
            const time = failure.time.toFixed(1);
            $("failureSummary").textContent = "首次失败 " + time + " s";
            $("failureJump").className = "replay-event-chip event-" + kind;
            $("failureJump").textContent = label + " " + time + " s";
            $("failureJump").setAttribute("aria-label", "定位首次" + label + "，" + time + " 秒");
        }
        renderEventTimeline();
        draw();
    }

    function exportBounds() {
        if (!episode) return null;
        const last = episode.frames.at(-1).step;
        const scope = $("replayExportScope").value;
        if (scope === "current") return [episode.frames[at].step, episode.frames[at].step];
        if (scope !== "range") return [1, last];
        const first = $("replayExportStart").valueAsNumber;
        const end = $("replayExportEnd").valueAsNumber;
        return Number.isInteger(first) && Number.isInteger(end) && first >= 1 && first <= end && end <= last ? [first, end] : null;
    }

    function updateExport() {
        $("replayExportForm").hidden = !episode;
        const range = $("replayExportScope").value === "range";
        $("replayExportRange").hidden = !range;
        $("replayExportStart").disabled = $("replayExportEnd").disabled = !range;
        const bounds = exportBounds();
        $("replayExport").disabled = !bounds;
        if (!bounds) {
            $("replayExportSummary").textContent = episode ? "请输入有效的起止仿真步。" : "";
            return;
        }
        const [first, last] = bounds;
        const startTime = episode.frames[first - 1].time.toFixed(1);
        const endTime = episode.frames[last - 1].time.toFixed(1);
        $("replayExportSummary").textContent = first === last
            ? "第 " + first + " 步 · " + startTime + " s"
            : (last - first + 1) + " 帧 · " + startTime + " 至 " + endTime + " s";
    }

    function exportEpisode(event) {
        event.preventDefault();
        const bounds = exportBounds();
        if (!bounds || loading) return;
        const [first, last] = bounds;
        const metadata = {
            schema: "r1_studio_episode_telemetry_v1", run_id: selected, seed: episode.seed,
            scene: data.scene, lineage: data.lineage, source_commit: data.source_commit,
            trajectory_sha256: data.trajectory_sha256,
        };
        const lines = episode.frames.slice(first - 1, last).map(frame => JSON.stringify({...metadata, frame}) + "\n");
        const url = URL.createObjectURL(new Blob(lines, {type: "application/x-ndjson"}));
        const link = document.createElement("a");
        const suffix = $("replayExportScope").value === "episode" ? "" : "-steps-" + first + "-" + last;
        link.href = url;
        link.download = "autodrive-" + selected + "-" + episode.seed + suffix + ".jsonl";
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function indexAtTime(wanted) {
        const frames = episode.frames;
        const right = frames.findIndex(frame => frame.time >= wanted);
        if (right < 0) return frames.length - 1;
        if (right === 0) return 0;
        return wanted - frames[right - 1].time <= frames[right].time - wanted ? right - 1 : right;
    }

    function jumpFailure(before) {
        if (firstFailure < 0 || !episode) return;
        seek(before ? indexAtTime(episode.frames[firstFailure].time - 4) : firstFailure);
    }

    function renderEventTimeline() {
        const root = $("additionalEvents");
        root.replaceChildren();
        events = firstFailure < 0 ? [] : [{index: firstFailure, button: $("failureJump")}];
        episode.frames.forEach((frame, index) => {
            for (const [position, {label, kind}] of outcomeData(frame).entries()) {
                if (index === firstFailure && position === 0) continue;
                const button = document.createElement("button");
                button.type = "button";
                button.className = "replay-event-chip event-" + kind;
                button.textContent = label + " " + frame.time.toFixed(1) + " s";
                button.setAttribute("aria-label", label + "，仿真时间 " + frame.time.toFixed(1) + " 秒，跳转到对应帧");
                button.addEventListener("click", () => seek(index));
                events.push({index, button});
                root.append(button);
            }
        });
        if (!events.length) root.textContent = "本回合无终止事件记录";
        root.hidden = !root.hasChildNodes();
    }

    function chart(canvas, frames, series, min, max) {
        const view = R1Road.surface(canvas, "#111f2a");
        if (!view) return;
        const {c, w, h} = view;
        const {left, top} = insets, right = w - insets.right, bottom = h - insets.bottom;
        const t0 = frames[0].time, t1 = frames.at(-1).time, tspan = Math.max(.1, t1 - t0);
        const xx = time => left + (time - t0) / tspan * (right - left);
        const yy = value => bottom - (value - min) / (max - min) * (bottom - top);
        const ticks = [min, (min + max) / 2, max];
        c.font = "11px system-ui, sans-serif";
        c.fillStyle = "#a8bbc7";
        c.textAlign = "right";
        for (const value of ticks) {
            const y = yy(value);
            R1Road.line(c, [[left, y], [right, y]], "#304451", 1);
            c.fillText(Number(value.toFixed(1)).toString(), left - 6, y + 4);
        }
        const frame = frames[at];
        const x = xx(frame.time);
        if (firstFailure >= 0 && firstFailure !== at) {
            const failureX = xx(frames[firstFailure].time);
            R1Road.line(c, [[failureX, top], [failureX, bottom]], R1Road.palette.event, 1, [3, 4]);
        }
        R1Road.line(c, [[x, top], [x, bottom]], "#dae4eb", 1, [4, 4]);
        for (const {color, read} of series) {
            R1Road.line(c, frames.map(item => [xx(item.time), yy(read(item))]), color, 1.7);
            c.beginPath();
            c.arc(x, yy(read(frame)), 3, 0, 2 * Math.PI);
            c.fillStyle = color;
            c.fill();
        }
        c.fillStyle = "#a8bbc7";
        c.textAlign = "left";
        c.fillText(t0.toFixed(1) + " s", left, h - 9);
        c.textAlign = "right";
        c.fillText(t1.toFixed(1) + " s", right, h - 9);
    }

    function seek(index) {
        if (!episode) return;
        stop();
        at = Math.max(0, Math.min(index, episode.frames.length - 1));
        draw();
    }

    function seekChart(canvas, event) {
        if (!episode) return;
        const rect = canvas.getBoundingClientRect();
        const width = Math.max(1, canvas.clientWidth - insets.left - insets.right);
        const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left - insets.left) / width));
        const frames = episode.frames;
        seek(indexAtTime(frames[0].time + ratio * (frames.at(-1).time - frames[0].time)));
    }

    function draw() {
        if (!episode) return;
        const frames = episode.frames, frame = frames[at], map = episode.map;
        const time = frame.time.toFixed(1), lastTime = frames.at(-1).time.toFixed(1);
        const own = R1Road.palette.self;
        const canvas = $("egoCanvas");
        if (map) {
            const trail = frames.slice(0, at + 1).map(f => [f.x, f.y]);
            R1Road.drawScene(canvas, map, frame, trail, follow);
            $("trafficCount").textContent = "交通车辆 " + frame.traffic.length + " 辆";
            canvas.dataset.actorCount = String(frame.traffic.length);
            canvas.dataset.mapFeatures = String(map.features.length);
        } else {
            R1Road.drawPath(canvas, frames, at);
        }
        chart($("speedCanvas"), frames, [{color: own, read: f => f.speed}], 0, peakSpeed);
        chart($("controlCanvas"), frames, [
            {color: own, read: f => f.action[0]},
            {color: R1Road.palette.traffic, read: f => f.action[1]},
            {color: R1Road.palette.route, read: f => f.learned_adapter_longitudinal_authority},
        ], -1, 1);
        for (const id of chartIds) {
            $(id).setAttribute("aria-valuemax", String(frames.length - 1));
            $(id).setAttribute("aria-valuenow", String(at));
            $(id).setAttribute("aria-valuetext", time + " 秒");
        }
        $("replaySlider").value = String(at);
        $("replaySlider").setAttribute("aria-valuetext", time + " 秒，第 " + frame.step + " 步");
        $("replayTime").textContent = time + " / " + lastTime + " s";
        const readings = [
            frame.speed.toFixed(2) + " m/s", frame.lane_offset.toFixed(2) + " m",
            (100 * frame.route_completion).toFixed(1) + "%", frame.action[0].toFixed(3),
            frame.action[1].toFixed(3), (100 * frame.learned_adapter_longitudinal_authority).toFixed(1) + "%",
        ];
        $("replayTelemetry").querySelectorAll("strong").forEach((node, i) => {
            if (node.textContent !== readings[i]) node.textContent = readings[i];
        });
  const gapRoot=$("laneGapDiagnostics"),gapValues=$("laneGapValues");gapValues.replaceChildren();
  const proxy=frame.neighbor_geometry,topology=frame.lane_topology,candidates=frame.lane_change_candidates;
  gapRoot.hidden=!proxy&&topology?.status!=="available"&&candidates?.status!=="measured";
  if(proxy){
   for(const [side,label] of [["left","左侧区域"],["right","右侧区域"]]){
    const item=proxy[side],card=document.createElement("div");card.className="lane-gap-card";
    const heading=document.createElement("strong");heading.textContent=label+" · 观测车辆 "+item.observed_actor_count;card.append(heading);
    const fields=[["前车间隙",item.front_gap_m],["后车间隙",item.rear_gap_m],["前向 TTC",item.front_ttc_s],["后向 TTC",item.rear_ttc_s]];
    for(const [name,value] of fields){const row=document.createElement("span");row.textContent=name+"："+(value===null||value===undefined?"无可计算值":Number(value).toFixed(2)+(name.includes("TTC")?" s":" m"));card.append(row);}
    if(candidates?.status==="measured"){
     const laneData=candidates[side];
     const fmt=item=>item?Number(item.net_gap_m).toFixed(2)+" m · TTC "+(item.ttc_s===null?"不可计算":Number(item.ttc_s).toFixed(2)+" s"):"未观测到同车道车辆";
     const candidate=document.createElement("span");
     candidate.textContent="原生车道前车："+fmt(laneData?.front);
     card.append(candidate);
     const rear=document.createElement("span");
     rear.textContent="原生车道后车："+fmt(laneData?.rear);
     card.append(rear);
     const observation=frame.lane_change_observation_v5;
     if(observation?.status==="measured"){
      const gain=document.createElement("span");
      const value=observation[side]?.front_speed_gain_vs_current_mps;
      gain.textContent="前车速度收益："+(value===null||value===undefined?"不可判定":Number(value).toFixed(2)+" m/s");
      card.append(gain);
      const route=document.createElement("span"),candidate=observation[side];
      route.textContent="路线兼容性："+(candidate?.route_compatible===true?"兼容":candidate?.route_compatible===false?"不兼容":"不可判定");
      card.append(route);
     }
    }
    gapValues.append(card);
   }
  }
  if(topology?.status==="available"){
   for(const [side,label] of [["left","左侧原生车道"],["right","右侧原生车道"]]){
    const lane=topology[side],card=document.createElement("div");card.className="lane-gap-card";
    const heading=document.createElement("strong");heading.textContent=label;card.append(heading);
    const fields=lane?[
     ["车道身份",lane.lane_id?.join(" → ")||"未知"],
     ["目标车道车辆",String(lane.assigned_vehicle_count)],
     ["下一路段连通",lane.connected_to_next_route===null?"路线终点/不适用":lane.connectivity_known?(lane.connected_to_next_route?"已确认存在连接":"未发现连接"):"不可判定"]
    ]:[["目标车道","当前路段不存在该侧参考车道"]];
    for(const [name,value] of fields){const row=document.createElement("span");row.textContent=name+"："+value;card.append(row);}
    gapValues.append(card);
   }
  }

        const outcomes = outcomeData(frame).map(event => event.label);
        const decision = frame.lane_change_decision_lc2;
        const decisionLabel = {keep: "保持车道", change_left: "建议左变道", change_right: "建议右变道"};
        const decisionText = decision?.action ? " · LC-2参考：" + (decisionLabel[decision.action] || decision.action) + "（不执行）" : "";
        $("replayEvent").textContent = "仿真步 " + frame.step + " / " + frames.length
            + (outcomes.length ? " · " + outcomes.join("、") : frame.terminated ? " · 回合结束" : "")
            + decisionText + " · 原始记录，不推断故障原因";
        for (const {button, index} of events) {
            if (at === index) button.setAttribute("aria-current", "true");
            else button.removeAttribute("aria-current");
        }
        updateExport();
    }

    window.addEventListener("DOMContentLoaded", () => {
        $("replaySeed").onchange = event => choose(event.target.value);
        $("cameraMode").onchange = event => {
            follow = event.target.value === "follow";
            draw();
        };
        $("replayExportForm").onsubmit = exportEpisode;
        $("replayExportScope").onchange = updateExport;
        $("replayExportStart").oninput = $("replayExportEnd").oninput = updateExport;
        $("failureBefore").onclick = () => jumpFailure(true);
        $("failureJump").onclick = () => jumpFailure(false);
        $("replaySlider").oninput = event => seek(Number(event.target.value));
        const observer = new ResizeObserver(() => draw());
        for (const id of ["egoCanvas", ...chartIds]) observer.observe($(id));
        for (const id of chartIds) {
            const canvas = $(id);
            canvas.tabIndex = 0;
            canvas.setAttribute("role", "slider");
            canvas.setAttribute("aria-label", id === "speedCanvas" ? "在车速曲线上定位回放时间" : "在控制指令曲线上定位回放时间");
            canvas.setAttribute("aria-valuemin", "0");
            canvas.addEventListener("click", event => seekChart(canvas, event));
            canvas.addEventListener("keydown", event => {
                if (!episode) return;
                const steps = {ArrowLeft: at - 1, ArrowDown: at - 1, ArrowRight: at + 1, ArrowUp: at + 1,
                    Home: 0, End: episode.frames.length - 1};
                if (Object.hasOwn(steps, event.key)) {
                    event.preventDefault();
                    seek(steps[event.key]);
                }
            });
        }
        $("replayReset").onclick = () => seek(0);
        $("replayPlay").onclick = () => {
            if (!episode || loading) return;
            if (timer !== null) {
                stop();
                return;
            }
            const last = episode.frames.length - 1;
            if (at === last) {
                at = 0;
                draw();
            }
            if (last === 0) return;
            $("replayPlay").textContent = "暂停";
            timer = setInterval(() => {
                at++;
                draw();
                if (at >= last) stop();
            }, 100);
        };
    });

    async function openEpisode(id, seed, failure) {
        await load(id);
        if (selected !== id || !data) return;
        $("replaySeed").value = String(seed);
        choose($("replaySeed").value);
        if (failure) jumpFailure(false);
    }

    return {load, clear, openEpisode};
})();
