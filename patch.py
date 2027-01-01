s = open('proof_char.py').read()
i = s.index('addons = os.path.join(')
j = s.index('log("user data", data)')
new = '''ext = bpy.utils.user_resource("EXTENSIONS", path="user_default", create=True)
shutil.copytree("/tmp/mpfb2/src/mpfb", ext + "/mpfb", dirs_exist_ok=True)
repos = bpy.context.preferences.extensions.repos
log("repos", [(r.module, r.enabled) for r in repos])
if not any(r.module == "user_default" for r in repos):
    repos.new(name="User Default", module="user_default")
addon_utils.extensions_refresh(ensure_wheels=False)
addon_utils.enable("bl_ext.user_default.mpfb", default_set=True, handle_error=lambda e: traceback.print_exc())
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.locationservice import LocationService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

log("location api", [n for n in dir(LocationService) if "user" in n])
data = LocationService.get_user_data()
'''
s = s[:i] + new + s[j:]
open('proof_char.py', 'w').write(s)
compile(s, 'proof_char.py', 'exec')
