for u in https://humanoit.dev https://www.humanoit.dev; do
  echo "== $u"
  curl -sL --max-time 40 -A 'Mozilla/5.0' -w '\nHTTP %{http_code} %{url_effective}\n' "$u" > /tmp/h.html
  tail -1 /tmp/h.html; echo "bytes $(wc -c </tmp/h.html)"
  grep -oiE '<title>[^<]*' /tmp/h.html | head -2
  grep -oiE '(name|property)="(og:)?description" content="[^"]{0,400}' /tmp/h.html | head -2
  grep -oiE 'https://github.com/[A-Za-z0-9_./-]+' /tmp/h.html | sort -u | head -8
done
echo '== REPOS'
for q in humanoit 'humanoit+mcp'; do
  curl -s --max-time 30 -H "Authorization: Bearer $GH_TOKEN" "https://api.github.com/search/repositories?q=$q&sort=stars&per_page=4" | python3 -c "
import sys, json
for r in json.load(sys.stdin).get('items', []):
    print(r['full_name'], r['stargazers_count'], (r.get('license') or {}).get('spdx_id'), r['pushed_at'][:10], r.get('homepage'), (r.get('description') or '')[:160])
"
done
