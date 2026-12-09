"""Run Tiny World v2 in volumes. Streams events to JSONL, checkpoints state.

Usage: python3 run2.py <data_dir> <turns> [seed]
Resumes from <data_dir>/state.json when present.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from world2 import World

def main():
    data = sys.argv[1]
    turns = int(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 20261208
    os.makedirs(data, exist_ok=True)
    log_path = os.path.join(data, "events.jsonl")
    state_path = os.path.join(data, "state.json")
    out = open(log_path, "a", encoding="utf-8")
    def emit(e):
        out.write(json.dumps(e, ensure_ascii=False) + "\n")
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            world = World.restore(json.load(f), seed, emit=emit)
        print(f"resumed at turn {world.turn}", flush=True)
    else:
        world = World(seed=seed, emit=emit)
        print(f"new world seeded {seed}", flush=True)
    start = world.turn
    for i in range(turns):
        world.step()
        if world.turn % 50 == 0:
            out.flush()
        if world.turn % 100 == 0:
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(world.snapshot(), f, ensure_ascii=False)
            print(f"turn {world.turn} pop {len(world.alive())} checkpointed", flush=True)
    out.flush()
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(world.snapshot(), f, ensure_ascii=False)
    out.close()
    print(f"done: turns {start} -> {world.turn}, pop {len(world.alive())}", flush=True)

if __name__ == "__main__":
    main()
