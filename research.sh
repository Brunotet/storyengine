echo '== director'
grep -nE '^(SIDES|ANGLES|MOVES|FRAMING|SLOT_BONE|NOMINAL_HEIGHT|MODEL|[A-Z_]{4,}) *=|move ==|"angle"|"move"|do == |kind == |\["kind"\]|get\("kind"|GENERATORS|report|loc, *tp|camera_state\(|bpy.ops.render|def main|def __init__|"look"|"model"' director.py | cut -c1-170
echo '== props'
grep -nE '^(LOOKS|GENERATORS|OCCLUDERS)|^def |"(dawn|day|night|overcast|storybook_dusk|golden_hall)"|anchors|trail_start|"entrance"' props.py | cut -c1-200
