extends Node3D

var events = preload("res://events.gd").new()
var mission: Dictionary
var targets := {}
var bounds := {}
var player := CharacterBody3D.new()
var camera := Camera3D.new()
var hud := Label.new()
var inventory := {}
var phase := "loading"
var remaining := 0.0
var index := 0
var score := 0
var use_requested := false

func xyz(v) -> Vector3:
    return Vector3(v[0], v[2], -v[1])

func _ready():
    mission = JSON.parse_string(FileAccess.get_file_as_string("res://mission.json"))
    var doc := GLTFDocument.new()
    var state := GLTFState.new()
    var data := FileAccess.get_file_as_bytes("res://world.bin")
    if doc.append_from_buffer(data, "res://", state) != OK:
        push_error("Cannot load world")
        get_tree().quit(1)
        return
    var world := doc.generate_scene(state)
    add_child(world)
    for node in world.find_children("*", "MeshInstance3D", true, false):
        if not node.mesh:
            continue
        var tag := str(node.name).get_slice("_", 0)
        # Thin decorative vegetation must not become a solid wall around the player.
        var words := str(node.name).to_lower().replace("_", " ").split(" ")
        if not tag.begins_with("Objective") and ("grass" in words or "grasses" in words or "foliage" in words or "leaves" in words):
            continue
        var body := StaticBody3D.new()
        var collision := CollisionShape3D.new()
        collision.shape = node.mesh.create_trimesh_shape()
        if not collision.shape:
            body.free()
            collision.free()
            continue
        collision.shape.backface_collision = true
        body.add_child(collision)
        node.add_child(body)
        if tag.begins_with("Objective"):
            var box: AABB = node.global_transform * node.get_aabb()
            if not targets.has(tag):
                targets[tag] = []
                bounds[tag] = box
            targets[tag].append(node)
            bounds[tag] = bounds[tag].merge(box)
            body.set_meta("target", tag)
    for step in mission.steps:
        if step.has("tag") and not targets.has(step.tag):
            push_error("Missing world geometry for " + step.tag)
            get_tree().quit(1)
            return
    var light := DirectionalLight3D.new()
    light.rotation_degrees = Vector3(-50, -35, 0)
    add_child(light)
    var env := Environment.new()
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color(0.75, 0.82, 0.94)
    env.ambient_light_energy = 0.75
    camera.environment = env
    var shape := CapsuleShape3D.new()
    shape.height = 1.7
    shape.radius = 0.23
    var collider := CollisionShape3D.new()
    collider.shape = shape
    collider.position.y = shape.height / 2
    player.add_child(collider)
    player.floor_snap_length = 0.24
    player.add_child(camera)
    camera.position.y = 1.55
    camera.near = 0.04
    add_child(player)
    hud.size.x = 1190
    hud.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    hud.position = Vector2(28, 24)
    hud.add_theme_font_size_override("font_size", 22)
    hud.add_theme_color_override("font_outline_color", Color(0.03, 0.05, 0.08))
    hud.add_theme_constant_override("outline_size", 6)
    add_child(hud)
    events.reset.connect(restore_objects)
    events.consumed.connect(remove_object)
    events.acquired.connect(store_item)
    restart()

func restore_objects():
    for group in targets.values():
        for mesh in group:
            mesh.show()
            for body in mesh.get_children():
                if body is StaticBody3D:
                    body.collision_layer = 1

func store_item(item: String):
    inventory[item] = true

func remove_object(_entity_id: String, tag: String):
    for mesh in targets[tag]:
        mesh.hide()
        for body in mesh.get_children():
            if body is StaticBody3D:
                body.collision_layer = 0

func restart():
    player.position = xyz(mission.spawn_m) + Vector3.UP * 0.05
    player.velocity = Vector3.ZERO
    var delta_pos = xyz(mission.steps[0].position_m) - player.position
    player.rotation.y = atan2(-delta_pos.x, -delta_pos.z)
    camera.rotation.x = -0.38
    inventory.clear()
    score = 0
    index = 0
    remaining = mission.time_limit_seconds
    use_requested = false
    phase = "ready"
    events.reset.emit()
    if DisplayServer.get_name() != "headless":
        Input.mouse_mode = Input.MOUSE_MODE_CAPTURED

func _unhandled_input(event):
    if event is InputEventKey and event.pressed and not event.echo:
        match event.keycode:
            KEY_ESCAPE: Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
            KEY_R: restart()
            KEY_E: use_requested = true
            KEY_ENTER:
                if phase == "ready": start_game()
    if event is InputEventMouseButton and event.pressed:
        Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
    if event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
        player.rotate_y(-event.relative.x * 0.003)
        camera.rotation.x = clamp(camera.rotation.x - event.relative.y * 0.003, -1.45, 1.45)

func component(step: Dictionary) -> Dictionary:
    return mission.components[step.target][step.component]

func can_act(step: Dictionary) -> bool:
    if not player.is_on_floor() or (step.has("requires") and not inventory.has(step.requires)):
        return false
    if not component(step).geometry:
        return player.position.distance_to(xyz(step.position_m)) <= step.range_m
    var box: AABB = bounds[step.tag]
    var near_point := player.position.clamp(box.position, box.end)
    var gap := player.position - near_point
    if Vector2(gap.x, gap.z).length() > step.range_m or abs(gap.y) > 1.7:
        return false
    var center := box.get_center()
    if not camera.is_position_in_frustum(center):
        return false
    var query := PhysicsRayQueryParameters3D.create(camera.global_position, center, 1, [player.get_rid()])
    var hit := get_world_3d().direct_space_state.intersect_ray(query)
    return not hit.is_empty() and hit.collider.get_meta("target", "") == step.tag

func start_game():
    phase = "playing"
    events.started.emit()

func finish(outcome: String):
    phase = outcome
    events.finished.emit(phase, score)

func advance(step: Dictionary):
    var completed_index := index
    index += 1
    if component(step).consume:
        events.consumed.emit(step.target, step.tag)
    if step.has("gives"):
        events.acquired.emit(step.gives)
    if step.points > 0:
        score += int(step.points)
        events.score_changed.emit(score)
    events.completed.emit(completed_index, step.target, step.action)
    if index == mission.steps.size():
        finish("won")

func _physics_process(delta):
    var move := Vector3(int(Input.is_key_pressed(KEY_D)) - int(Input.is_key_pressed(KEY_A)), 0,
                        int(Input.is_key_pressed(KEY_S)) - int(Input.is_key_pressed(KEY_W)))
    if phase == "ready" and (move.length() > 0 or use_requested):
        start_game()
    var prompt := ""
    if phase == "playing":
        remaining = max(0.0, remaining - delta)
        if remaining <= 0:
            finish("expired")
        else:
            var speed := player.basis * move.normalized() * 3.2
            player.velocity = Vector3(speed.x, player.velocity.y - 16 * delta, speed.z)
            player.move_and_slide()
            var step: Dictionary = mission.steps[index]
            if can_act(step):
                prompt = "E  " + step.action.to_upper()
                if component(step).trigger == "enter" or use_requested:
                    advance(step)
                    prompt = ""
    use_requested = false
    var title = mission.steps[index].label if index < mission.steps.size() else "Complete"
    if phase == "ready": prompt = "Enter to start   /   WASD move   /   Mouse look   /   E use"
    if phase in ["won", "expired"]: prompt = "R  Restart"
    hud.text = "%s    %.1f s    %d pts\n%s\n%s" % [phase.to_upper(), remaining, score, title, prompt]
