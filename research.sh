U='https://www.facebook.com/reel/2896080447432620/'
cat > /tmp/meta.py <<'EOF'
import re, sys, html
s = sys.stdin.read()
for k, v in re.findall(r'<meta[^>]*?(?:property|name)="(og:title|og:description|description)"[^>]*?content="([^"]*)"', s):
    print(k, '::', html.unescape(v)[:1800])
for v in re.findall(r'"message":\{"text":"((?:[^"\\]|\\.){20,})"', s)[:2]:
    print('message ::', v.encode().decode('unicode_escape', 'replace')[:1800])
t = re.search(r'<title[^>]*>(.*?)</title>', s, re.S)
print('bytes', len(s), '| title', html.unescape(t.group(1))[:200] if t else None)
EOF
echo '== FACEBOOK'
for UA in 'facebookexternalhit/1.1' 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'; do
  curl -sL --max-time 40 -A "$UA" -H 'Accept-Language: en-US' "$U" | python3 /tmp/meta.py
done
echo '== REPOS'
for q in meshmuse kimodo mpfb2 rhubarb-lip-sync TRELLIS; do
  echo "-- $q"
  curl -s --max-time 30 -H "Authorization: Bearer $GH_TOKEN" "https://api.github.com/search/repositories?q=$q+in:name&sort=stars&per_page=3" | python3 -c "
import sys, json
for r in json.load(sys.stdin).get('items', []):
    print(r['full_name'], r['stargazers_count'], (r.get('license') or {}).get('spdx_id'), r['pushed_at'][:10], (r.get('description') or '')[:120])
"
done
echo '== KIMODO README'
curl -sL --max-time 30 https://raw.githubusercontent.com/nv-tlabs/kimodo/main/README.md | grep -iE 'vram|GPU memory|[0-9] ?GB|license|offload|TEXT_ENCODER' | head -20
