extends "check_discovery.gd"
func run():
    var world = load("res://main.tscn").instantiate()
    var trace := []
    world.events.reset.connect(func(): trace.append("reset"))
    world.events.started.connect(func(): trace.append("start"))
    world.events.acquired.connect(func(item): trace.append(item))
    world.events.consumed.connect(func(id, _tag): trace.append("remove:" + id))
    world.events.completed.connect(func(_index, _id, action): trace.append(action))
    world.events.finished.connect(func(outcome, _score): trace.append(outcome))
    var scores := []
    world.events.score_changed.connect(func(total): scores.append(total))
    root.add_child(world)
    await physics_frame
    press(KEY_W)
    for n in 180:
        await physics_frame
        if world.can_act(world.mission.steps[0]): break
    press(KEY_W, false)
    press(KEY_E)
    await physics_frame
    press(KEY_E, false)
    if world.index != 1 or not world.inventory.has("permission"): return fail("inspect")
    press(KEY_E)
    await physics_frame
    press(KEY_E, false)
    if world.index != 2 or world.score != int(world.mission.steps[0].points + world.mission.steps[1].points) or not world.inventory.has("cargo"): return fail("pickup")
    for node in world.targets[world.mission.steps[1].tag]:
        if node.visible: return fail("not removed")
    press(KEY_S)
    for n in 180:
        await physics_frame
        if world.phase == "won": break
    press(KEY_S, false)
    if world.phase != "won" or world.score != 100: return fail("return")
    press(KEY_R)
    await physics_frame
    if not world.inventory.is_empty(): return fail("reset")
    for node in world.targets[world.mission.steps[1].tag]:
        if not node.visible: return fail("restore")
    var expected := ["reset", "start", "permission", "interact", "remove:" + world.mission.steps[1].target,
                     "cargo", "pickup", "reach", "won", "reset"]
    if trace != expected or scores.is_empty() or scores.back() != 100:
        return fail("Unexpected events: " + str(trace) + str(scores))
    print("Events: ", trace, " scores: ", scores)
    print("PASS inspect -> pickup -> return -> 100 points -> restart")
    quit()
