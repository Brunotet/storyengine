for q in apech 'apech+tts' 'apech+voice'; do
  echo "-- gh $q"
  curl -s -H "Authorization: Bearer $GH_TOKEN" "https://api.github.com/search/repositories?q=$q&sort=stars&per_page=4" | jq -r '.items[] | "\(.full_name) \(.stargazers_count) \(.description // "" | .[0:110])"'
done
echo '-- hf models'
curl -s "https://huggingface.co/api/models?search=apech&sort=downloads&limit=8" | jq -r '.[] | "\(.id) \(.downloads) \(.pipeline_tag)"'
echo '-- hf spaces'
curl -s "https://huggingface.co/api/spaces?search=apech&limit=8" | jq -r '.[].id'
