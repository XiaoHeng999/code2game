"""Offline Code2Games regression benchmark on local fixtures. No model calls.

Run from the project root, with the two archived bridge scenes and the Song
riding GLBs and asset plan present under output/game_staging and assets:

    .venv/bin/python scripts/evaluate_scenes.py --output output/new_eval \
        --blender /path/to/blender-4.2 --bridge-blender /path/to/blender-4.5

Choose an unused output directory. --scratch /dev/shm keeps transient Blender
files off disk on Linux. A nonzero exit indicates missing fixtures or execution
errors. Inspect metrics.json for capability failures even after a successful run.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from backend_router import Router

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/"scripts"
STAGES = ROOT/"output/game_staging"
BRIDGES = ("zhaogouqiao_codex_20261124", "zhaogouqiao_consistency_v2")
PYTHON = sys.executable


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def run(command, log, **env):
    start = time.perf_counter()
    with log.open("w") as stream:
        subprocess.run(command, cwd=ROOT, env=dict(os.environ, **env), check=True,
                       stdout=stream, stderr=subprocess.STDOUT)
    return round(time.perf_counter()-start, 3)


def measure(blender, scene, mode, source, job):
    run([blender,"-b","--factory-startup","--disable-autoexec",scene,"--python-exit-code","1",
         "-P",SCRIPTS/"blender_eval.py","--",mode,source,job],job/"measure.log")
    return read(job/"geometry.json")


def bridge(name, job, blender):
    source = STAGES/name
    packet = source/"default_camera_packet"
    elements = read(packet/"gameplay_placement_plan.json")
    rules = read(packet/"game_rule_plan.json")["game_rule_plan"]
    if "interact" not in rules["win_condition"].lower():
        raise ValueError("Unexpected bridge fixture")
    target, = [p for p in elements["placement_plan"]["elements"] if p["element_type"]=="objective_object"]
    for variant in ("baseline", "explicit"):
        if variant == "explicit":
            target["event_type"] = "interact"
        plan = job/(variant+"_placements.json")
        save(plan,elements)
        run([PYTHON, SCRIPTS.parent/"gameplay_logic/build_gameplay_path.py",
             "--placement_plan",plan,"--asset_plan",source/"asset_realization/asset_plan.json",
             "--output",job/(variant+".json")],job/(variant+".log"))
    result = measure(blender,source/"staged_scene.blend","bridge",source,job)
    for row in result.values():
        row["passed"] = bridge_pass(row, rules["time_limit_seconds"])
    result["win_condition"] = rules["win_condition"]
    result["limit_seconds"] = rules["time_limit_seconds"]
    return result


def bridge_pass(row, limit):
    return (row["interaction_planned"] and row["timing_ok"] and row["seconds"] <= limit
            and row["first_hits"].get("ground",0)==row["samples"] and row["eye_ray_hits_chest"]
            and not row["inside_box_xy"] and 0 < row["gap_to_box_xy_m"] <= .75)


def props(job, blender):
    import trimesh
    config = read(SCRIPTS/"backends.extended.json")
    config["policy"]["history"] = "history.sqlite"
    save(job/"config.json",config)
    plan = SCRIPTS/"props.example.json"
    router = Router(job/"config.json")
    if any(router.plan(a)["mesh"]["kind"]!="procedural" for a in read(plan)["assets"]):
        raise ValueError("Fixture requires procedural routing")
    pipeline = [PYTHON,SCRIPTS/"run_codex_pipeline.py"]
    seconds = {}
    for cmd in ("images","meshes"):
        seconds[cmd] = run([*pipeline,cmd,"--demo","props","--asset-plan",plan,"--blender",blender,
                            "--backend-config",job/"config.json","--codex","unavailable"],
                           job/(cmd+".log"),CODE2WORLDS_ROOT=str(job))
    gen = job/"output/game_staging/props/asset_generation"
    images = read(gen/"codex_image_manifest.json")["assets"]
    results = []
    for item in read(gen/"finished/asset_plan.json")["assets"]:
        files = [item["expected_glb_path"], *[i["path"] for i in item["lods"]], item["collision"]["path"]]
        meshes = [trimesh.load(path,force="mesh") for path in files]
        faces = [len(m.faces) for m in meshes]
        size = meshes[0].extents[[0,2,1]]
        error = max(abs(size/item["expected_size_meters"]-1))
        results.append(dict(asset=item["asset_id"],triangles=faces[:-1],collision=faces[-1],
                            max_size_error_pct=round(float(error)*100,4),
                            passed=bool(error < .05 and min(faces)>0 and
                                        all(a>b for a,b in zip(faces[:-2],faces[1:-1])))))
    return {"results":results,"seconds":seconds,"skipped_images":sum(i["status"]=="not_required" for i in images)}


def riding(job, blender):
    source = STAGES/"song_riding_20261124/asset_realization/asset_plan.json"
    original = read(source)
    for asset in original["assets"]:
        asset["expected_glb_path"] = str(ROOT/asset["expected_glb_path"])
    source = job/"plan.json"
    save(source,original)
    run([PYTHON,SCRIPTS/"run_codex_pipeline.py","ir","--assets-only","--demo","horse",
         "--asset-plan",source],job/"ir.log",CODE2WORLDS_ROOT=str(job))
    ir = job/"output/game_staging/horse/game_ir.json"
    build = job/"build"
    seconds = run([PYTHON,SCRIPTS/"run_dynamic.py","--ir",ir,
                   "--profile",SCRIPTS/"dynamics/riding.json","--output",build,
                   "--blender",blender,"--ue5","--preview"],job/"build.log")
    result = measure(blender,build/"world.blend","ride",build,job)
    result.update(seconds=seconds, fbx=read(build/"UE5/blender_readback.json"))
    return result


def route_suite():
    router = Router(SCRIPTS/"backends.adaptive.json")
    # Target is the suitability of the seven templates, not the quality of a cloud model.
    cases = [
        ("Wooden Chest","Closed wooden treasure chest","chest"),
        ("Gold Coin","Single gold coin","coin"),
        ("Rock","A small smooth stone","rock"),
        ("木箱","方形木制运输箱","crate"),
        ("Sphere","A plain sphere","sphere"),
        ("Cylinder","Simple cylinder","cylinder"),
        ("Horse","Horse with four legs",None),
        ("战马","带缰绳和马鞍的战马",None),
        ("Chest armor","A steel breastplate worn on the torso",None),
        ("Rock arch","A tall natural arch with an opening",None),
        ("Coin purse","Leather pouch with drawstrings",None),
        ("宝箱","需要打开盖子的可交互宝箱",None),
        ("Wooden chest","Hinged lid that opens",None),
        ("Golden coin","Ornate inscription on both sides",None)
    ]
    rows = []
    for name, prompt, expected in cases:
        item = dict(asset_id="probe", asset_name=name, generation_prompt_en=prompt, flat_base_policy="allow")
        route = router.asset("mesh", item)
        shape = route.get("shape")
        rows.append({"name":name, "prompt":prompt, "expected":expected, "shape":shape,
                     "provider":route["provider"], "passed":expected==shape})
    return rows


def summarize(results):
    lines = ["# Code2Games 离线场景评测", "",
             "使用现有场景输入重新运行本地阶段。没有调用远端模型、执行 UE5 或验证玩家输入与胜负结算。", ""]
    for key, row in results.items():
        if isinstance(row,dict) and "error" in row:
            lines.append(f"- {key} 未能完成，详见 metrics.json。")
    routes = results["routing"]
    lines.extend(["", "## 模板选择", "",
                  f"手工挑选的边界用例中，{sum(r['passed'] for r in routes)}/{len(routes)} 符合预期。只检查应否使用指定的静态模板，不代表线上准确率。",
                  "", "| 输入 | 预期 | 实际 |", "|---|---|---|"])
    for row in routes:
        lines.append(f"| {row['name']} · {row['prompt']} | {row['expected'] or '不用模板'} | {row['shape'] or '不用模板'} |")
    props = results["props"]
    if "results" in props:
        lines.extend(["","## 道具建模与后处理","",
                      f"新生成的道具中有 {props['skipped_images']} 件跳过生图。建模及 Blender 后处理耗时 {props['seconds']['meshes']} 秒，单次本机测量。",
                      "通过条件为尺寸各轴相对误差小于 5%，网格与碰撞体非空，已配置的 LOD 三角面数依次下降。", "",
                      "| 道具 | 三角面数 | 碰撞面数 | 结果 |","|---|---|---|---|"])
        for row in props["results"]:
            lines.append(f"| {row['asset']} | {row['triangles']} | {row['collision']} | {'通过' if row['passed'] else '失败'} |")
    lines.extend(["","## 桥边宝箱交互","",
                  "复用两个已装配场景及其资产、放置计划，重新生成路径。对照组只在计划副本中指定 event_type=interact。",
                  "通过条件包括角色终点在目标水平包围盒外且间隔不超过 0.75 米，按时生成目标交互事件，时序与锚点检查通过，末端视线命中宝箱，路径采样首个落点均为地面。",
                  "每隔最多 10 厘米对节拍间直线段投射向下射线，使用 1.55 米眼高。此处是几何代理检测，没有执行连续角色碰撞、遮挡全覆盖或运行时交互。","",
                  "| 布局 | 输入 | 终点事件 | 时长（秒） | 地面样本 | 水平间隔（米） | 结果 |","|---|---|---|---|---|---|---|"])
    for name in BRIDGES:
        for key,label in [("baseline","原计划"),("explicit","显式交互")]:
            if key in results[name]:
                r = results[name][key]
                lines.append(f"| {name} | {label} | {r['event']} | {r['seconds']:.2f} | {r['first_hits'].get('ground',0)}/{r['samples']} | {r['gap_to_box_xy_m']:.3f} | {'通过' if r['passed'] else '失败'} |")
    ride = results["riding"]
    if "frames" in ride:
        lines.extend(["","## 骑乘快步","",
                      f"使用已有马和骑手 GLB 重新绑定、烘焙、生成地形并导出 FBX。{ride['frames']} 帧的构建和回读耗时 {ride['seconds']} 秒，含单帧预览，不含视频渲染。",
                      f"按快步相位划分支撑期，{ride['stance_within_3cm']}/{ride['stance_samples']} 个支撑期蹄底采样距地表不超过 3 厘米。所有采样中最深穿地 {ride['worst_penetration_cm']} 厘米，支撑期逐帧水平位移 P95 为 {ride['stance_xy_drift_cm_per_frame_p95']} 厘米。",
                      "按静止姿态四个象限分别选择底部 3 厘米内的顶点，每帧测量该簇最低点到实际地表的垂直距离。不能据此排除其他部位的穿插。",
                      "", "![本次骑乘预览](riding.png)"])
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN","blender"))
    parser.add_argument("--bridge-blender", help="Blender 4.5 for stored bridge scenes")
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    dest = args.output.resolve()
    dest.mkdir(parents=True,exist_ok=False)
    results = {"routing":route_suite()}
    with tempfile.TemporaryDirectory(dir=args.scratch) as tmp:
        for name in ["props",*BRIDGES,"riding"]:
            job = Path(tmp).resolve()/name
            job.mkdir()
            print(name,flush=True)
            try:
                if name == "props":
                    data = props(job,args.blender)
                elif name == "riding":
                    data = riding(job,args.blender)
                    shutil.copyfile(job/"build/preview.png",dest/"riding.png")
                else:
                    data = bridge(name,job,args.bridge_blender or args.blender)
                results[name] = data
            except Exception as error:
                results[name] = {"error":str(error)}
            for path in job.rglob("*.log"):
                shutil.copyfile(path,dest/(name+"_"+"_".join(path.relative_to(job).parts)))
            save(dest/"metrics.json",results)
    (dest/"report.md").write_text(summarize(results), encoding="utf8")
    if any("error" in row for row in results.values()):
        raise SystemExit("Some fixtures failed to run. See metrics.json and logs.")


if __name__ == "__main__":
    main()
