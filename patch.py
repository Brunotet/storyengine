s = open('proof_char.py').read()
old = '''import addon_utils
import bpy
'''
assert s.count(old) == 1
s = s.replace(old, '''import bpy
import addon_utils
''')
open('proof_char.py', 'w').write(s)
