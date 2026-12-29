for b in main master; do
  curl -sfL --max-time 40 https://raw.githubusercontent.com/azakhary/humanoit/$b/README.md > /tmp/r.md && break
done
echo "bytes $(wc -c </tmp/r.md)"
grep -iE 'mcp|headless|export|glb|gltf|vrm|fbx|skeleton|mixamo|blendshape|arkit|viseme|license|webgpu|command.line|server' /tmp/r.md | cut -c1-200 | head -30
