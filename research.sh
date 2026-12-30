echo '== kimodo.cpp'
curl -sfL --max-time 40 https://raw.githubusercontent.com/localai-org/kimodo.cpp/HEAD/README.md | grep -iE 'cpu|RAM|memory|seconds|bvh|fbx|gltf|huggingface.co' | cut -c1-180 | head -16
echo '== llama release'
curl -s -H "Authorization: Bearer $GH_TOKEN" 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=3' | jq -r '.[] | .assets[] | .name' | grep -i ubuntu | head -5
echo '== bonsai'
curl -sIL --max-time 40 https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF/resolve/main/Ternary-Bonsai-2.5-27B-Q2_0.gguf | grep -iE '^HTTP|^content-length' | tail -2
echo "cpus $(nproc)"; free -g | head -2; df -h . | tail -1
