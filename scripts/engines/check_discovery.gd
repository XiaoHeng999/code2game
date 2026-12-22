# Run with godot --headless --path PROJECT --script /absolute/path/check_discovery.gd
extends SceneTree

func press(code, down = true):
    var event := InputEventKey.new()
    event.keycode = code
    event.physical_keycode = code
    event.pressed = down
    if code in [KEY_W, KEY_S]:
        Input.parse_input_event(event)
    else:
        root.push_input(event)
    Input.flush_buffered_events()

func _initialize():
    run.call_deferred()

func run():
    var world = load("res://main.tscn").instantiate()
    var results := []
    world.events.finished.connect(func(outcome, points): results.append([outcome, points]))
    root.add_child(world)
    await physics_frame
    press(KEY_E)
    await physics_frame
    if world.phase != "playing" or world.score != 0:
        return fail("Distant interaction " + world.phase)
    press(KEY_E, false)
    press(KEY_W)
    for n in 180:
        await physics_frame
        if world.can_act(world.mission.steps[0]):
            break
    press(KEY_W, false)
    for k in world.player.get_slide_collision_count():
        print("contact ", world.player.get_slide_collision(k).get_collider().get_parent().name)
    print("position=", world.player.position, " grounded=", world.player.is_on_floor(),
          " bounds=", world.bounds, " time=", world.remaining)
    press(KEY_E)
    await physics_frame
    press(KEY_E, false)
    press(KEY_E)
    await physics_frame
    if world.phase != "won" or world.score != 100:
        return fail("Expected single 100-point discovery, got %s %s" % [world.phase, world.score])
    press(KEY_E, false)
    press(KEY_R)
    await physics_frame
    press(KEY_R, false)
    if world.phase != "ready" or world.score != 0:
        return fail("Restart")
    press(KEY_ENTER)
    for n in int(world.mission.time_limit_seconds * Engine.physics_ticks_per_second) + 5:
        await physics_frame
    if world.phase != "expired" or world.score != 0:
        return fail("Timeout")
    if results != [["won", 100], ["expired", 0]]:
        return fail("Unexpected game outcomes " + str(results))
    print("PASS: distant rejection, walk, interaction, score once, restart, timeout")
    quit()

func fail(message):
    push_error(message)
    quit(1)
