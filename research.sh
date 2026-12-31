for q in 'apec+tts' 'apex+tts' 'apec+voice' 'apec+audio'; do
  echo "-- gh $q"
  curl -s -H "Authorization: Bearer $GH_TOKEN" "https://api.github.com/search/repositories?q=$q&sort=stars&per_page=3" | jq -r '.items[] | "\(.full_name) \(.stargazers_count) \(.description // "" | .[0:110])"'
done
for q in apec apex-tts; do
  echo "-- hf $q"
  curl -s "https://huggingface.co/api/models?search=$q&sort=downloads&limit=8" | jq -r '.[] | "\(.id) \(.downloads) \(.pipeline_tag)"'
done
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  echo "$f"; curl -sIL https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$f | grep -iE '^HTTP|^content-length' | tail -2
done
