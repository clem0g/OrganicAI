#!/usr/bin/env bash
# demo.sh — a guided click-through of every endpoint for your walkthrough video.
# Start the server first in another terminal:  python app.py
# Then run:  bash demo.sh
set -e
BASE="http://localhost:5000"
pp() { python3 -m json.tool; }

echo "=== 1. Health check ==="
curl -s $BASE/health | pp

echo; echo "=== 2. Submit likely-AI text ==="
AI=$(curl -s -X POST $BASE/submit -H "Content-Type: application/json" -d '{
  "text": "Artificial intelligence represents a transformative paradigm shift in modern society. It is important to note that while the benefits of AI are numerous, it is equally essential to consider the ethical implications. Furthermore, stakeholders across various sectors must collaborate to ensure responsible deployment.",
  "creator_id": "demo-ai"}')
echo "$AI" | pp
CID=$(echo "$AI" | python3 -c "import sys,json;print(json.load(sys.stdin)['content_id'])")

echo; echo "=== 3. Submit likely-human text ==="
curl -s -X POST $BASE/submit -H "Content-Type: application/json" -d '{
  "text": "ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after. probably wont go back unless someone drags me there",
  "creator_id": "demo-human"}' | pp

echo; echo "=== 4. Appeal the first classification (content_id=$CID) ==="
curl -s -X POST $BASE/appeal -H "Content-Type: application/json" -d "{
  \"content_id\": \"$CID\",
  \"creator_reasoning\": \"I wrote this myself. English is my second language so my style is formal.\"}" | pp

echo; echo "=== 5. Read the audit log ==="
curl -s $BASE/log | pp

echo; echo "=== 6. Reviewer appeal queue ==="
curl -s $BASE/appeals | pp

echo; echo "=== 7. Earn a verified-human certificate ==="
curl -s -X POST $BASE/verify -H "Content-Type: application/json" -d '{
  "creator_id": "demo-human",
  "attestation": "I am a human and this is my original work"}' | pp

echo; echo "=== 8. Analytics ==="
curl -s $BASE/stats | pp
