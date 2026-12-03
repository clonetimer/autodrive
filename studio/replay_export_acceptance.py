"""Compare browser JSONL downloads with the real trajectory and scene archives."""

import json

from playwright.sync_api import expect

from contract import SOURCE_COMMIT, read, require, sha
from replay import FIELDS, FLAGS
from scene_record import SCENE_FILE


def check_replay_exports(page, folder, seed):
    trajectory = folder / "trajectories.json"
    rows = [row for row in read(trajectory) if row["seed"] == seed]
    require(rows and all(row["backend"] == "metadrive" for row in rows), "missing MetaDrive trajectory")
    raw_scene = folder / SCENE_FILE
    geometry = None
    if raw_scene.is_file():
        geometry = next(item["frames"] for item in read(raw_scene)["episodes"] if item["seed"] == seed)
        require(len(geometry) == len(rows), "scene timeline length differs from telemetry")

    req = read(folder / "request.json")
    identity = {
        "schema": "r1_studio_episode_telemetry_v1",
        "run_id": folder.name,
        "seed": seed,
        "scene": req["scene"],
        "lineage": req["lineage"],
        "source_commit": SOURCE_COMMIT,
        "trajectory_sha256": sha(trajectory),
    }
    expect(page.locator("#replay")).to_be_visible()
    page.locator("#replaySeed").select_option(str(seed))
    scope = page.locator("#replayExportScope")
    disclosure = page.locator("#replayExportDetails")
    if disclosure.count() and disclosure.get_attribute("open") is None:
        disclosure.locator("summary").click()
    button = page.locator("#replayExport")

    def download(first, last, suffix):
        with page.expect_download() as pending:
            button.click()
        result = pending.value
        require(
            result.suggested_filename == f"autodrive-{folder.name}-{seed}{suffix}.jsonl",
            "unexpected JSONL filename",
        )
        with result.path().open(encoding="utf-8") as stream:
            records = [json.loads(line) for line in stream]
        require(len(records) == last - first + 1, "JSONL range length differs from selection")
        for index, record in enumerate(records, start=first - 1):
            row = rows[index]
            expected_frame = {key: row[key] for key in (*FIELDS, *FLAGS, "step", "action")}
            if geometry is not None:
                expected_frame.update({key: geometry[index][key] for key in ("ego", "traffic", "route")})
            require(record == {**identity, "frame": expected_frame}, f"source frame differs at {index + 1}")

    scope.select_option("episode")
    download(1, len(rows), "")

    failure = next((i + 1 for i, row in enumerate(rows) if row["collision"] or row["out_of_road"]), None)
    step = failure or len(rows)
    if failure:
        page.locator("#failureJump").click()
    else:
        page.locator("#replaySlider").evaluate(
            "(control, index) => {control.value = index; control.dispatchEvent(new Event('input'));}",
            step - 1,
        )
    scope.select_option("current")
    expect(page.locator("#replayExportSummary")).to_contain_text(f"第 {step} 步")
    download(step, step, f"-steps-{step}-{step}")

    scope.select_option("range")
    first = max(1, step - 2)
    start, end = page.locator("#replayExportStart"), page.locator("#replayExportEnd")
    start.fill(str(first))
    end.fill("0")
    expect(button).to_be_disabled()
    end.fill(str(step))
    expect(button).to_be_enabled()
    download(first, step, f"-steps-{first}-{step}")

    return {
        "seed": seed, "frames": len(rows), "success": rows[-1]["success"],
        "failure_step": failure, "scene_geometry": geometry is not None,
    }
