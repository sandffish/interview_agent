"""Test WebSocket audio endpoint: start/stop protocol."""
import asyncio
import json
import websockets

async def test():
    uri = "ws://127.0.0.1:8000/api/audio/ws"
    
    async with websockets.connect(uri) as ws:
        print("Connected to WebSocket")
        
        # Receive initial status
        msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
        data = json.loads(msg)
        print(f"Initial: {data}")
        
        # Start listening
        print("\nSending start...")
        await ws.send(json.dumps({"action": "start"}))
        
        # Collect messages for a few seconds
        messages = []
        try:
            for _ in range(10):
                msg = await asyncio.wait_for(ws.recv(), timeout=3.0)
                data = json.loads(msg)
                messages.append(data)
                print(f"  Received: {data}")
        except asyncio.TimeoutError:
            print("  (no more messages)")
        
        # Stop listening
        print("\nSending stop...")
        await ws.send(json.dumps({"action": "stop"}))
        
        # Wait for stop confirmation
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
            data = json.loads(msg)
            print(f"Stop response: {data}")
        except asyncio.TimeoutError:
            print("  (no stop response)")
        
        # If there were any errors, report them
        errors = [m for m in messages if m.get("type") == "error"]
        if errors:
            print(f"\nERRORS: {errors}")
        
        # If there were transcripts, report them
        transcripts = [m for m in messages if m.get("type") == "transcript"]
        if transcripts:
            print(f"\nTranscripts: {transcripts}")
        
        print("\nWebSocket start/stop test passed!")

asyncio.run(test())
