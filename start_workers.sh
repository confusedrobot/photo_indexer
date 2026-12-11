#!/bin/bash
# Start 1 GPU worker + 3 CPU workers for parallel processing

MODEL_DIR="$HOME/models/MiniCPM-V-2.6-Q4_K_M"
MODEL="$MODEL_DIR/ggml-model-Q4_K_M.gguf"
MMPROJ="$MODEL_DIR/mmproj-model-f16.gguf"
LLAMA_SERVER_CUDA="$HOME/llmlab/engines/ik_llama.cpp/build-cuda/bin/llama-server"
LLAMA_SERVER_CPU="$HOME/llmlab/engines/llama.cpp/build/bin/llama-server"

# Kill any existing servers
pkill -f "llama-server.*port 808[4-7]"

echo "Starting 1 GPU worker (port 8084)..."
nohup $LLAMA_SERVER_CUDA \
    -m "$MODEL" --mmproj "$MMPROJ" \
    -c 4096 -t 9 --port 8084 -ngl 99 \
    > "$HOME/llmlab/llama_server_worker_4.log" 2>&1 &
echo $! > "/tmp/llama_worker_4.pid"
sleep 10

# Start 3 CPU workers on ports 8085-8087
for i in {5..7}; do
    port=$((8080 + i))
    log="$HOME/llmlab/llama_server_worker_$i.log"
    echo "Starting CPU worker $i on port $port..."
    nohup $LLAMA_SERVER_CPU \
        -m "$MODEL" --mmproj "$MMPROJ" \
        -c 4096 -t 9 --port $port \
        > "$log" 2>&1 &
    echo $! > "/tmp/llama_worker_$i.pid"
    sleep 5
done

# Wait for all to be healthy
for i in {4..7}; do
    port=$((8080 + i))
    for attempt in {1..15}; do
        if curl -s "http://localhost:$port/health" 2>/dev/null | grep -q "ok"; then
            echo "Worker $i (port $port) ready"
            break
        fi
        sleep 3
    done
done

echo "All 4 workers started (1 GPU + 3 CPU) on ports 8084-8087"
