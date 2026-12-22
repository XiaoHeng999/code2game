extends RefCounted
# Owned by one running world. Subscribers receive values, never mutable mission steps.
signal reset
signal started
signal consumed(entity_id: String, mesh_tag: String)
signal acquired(item: String)
signal score_changed(total: int)
signal completed(step_index: int, entity_id: String, action: String)
signal finished(outcome: String, total: int)
