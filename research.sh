curl -sfL --max-time 40 https://raw.githubusercontent.com/azakhary/humanoit/HEAD/docs/browser-and-mcp.md > /tmp/r.md
echo "bytes $(wc -c </tmp/r.md)"
head -c 3500 /tmp/r.md
echo
echo '--- TOOLS'
grep -iE 'headless|playwright|puppeteer|export|tool' /tmp/r.md | cut -c1-200 | head -20
