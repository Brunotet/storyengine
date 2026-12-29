import json


def sub(s, old, new):
    assert s.count(old) == 1, (old[:70], s.count(old))
    return s.replace(old, new)


st = json.load(open('story_shepherd.json'))
[a for a in st['assets'] if a['id'] == 'flower'][0]['params']['height'] = 0.5
for sh in st['shots']:
    for e in sh['events']:
        if e.get('to_prop') == 'hat':
            e['scale'] = 0.52
        if sh['id'] == 's03' and e['do'] == 'move':
            e['path'] = [[0.03, -0.02, 'flower_spot']]
json.dump(st, open('story_shepherd.json', 'w'), indent=1)

d = open('director.py').read()
d = sub(d, '"reach": lambda s: {"Spine": (1.0, 0.0, -0.1), "RightArm": (0.15, 0.1, -1.0), "RightForeArm": (0.12, 0.0, -1.0)},', '"reach": lambda s: {"Spine": (1.0, 0.0, -0.15), "RightArm": (0.2, 0.1, -1.0), "RightForeArm": (0.2, 0.0, -1.0), "LeftArm": (0.1, -0.2, -1.0), "LeftForeArm": (0.2, -0.1, -1.0)},')
open('director.py', 'w').write(d)
