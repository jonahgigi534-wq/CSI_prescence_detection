from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
from database import init_db, get_today_history
from logger import logger_instance
from csi_bridge import bridge
from origin_guard import OriginGuard


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger_instance.start()
    await bridge.start()
    await bridge.start_udp_receiver(port=5005)
    try:
        yield
    finally:
        logger_instance.stop()
        bridge.stop()


app = FastAPI(title="PresenceApp API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # OriginGuard has already turned away other websites
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(OriginGuard)


# ---------------------------------------------------------------- WebSocket

@app.websocket("/ws/sensing")
async def ws_sensing(websocket: WebSocket):
    await websocket.accept()
    await bridge.add_client(websocket)
    try:
        while True:
            # Keep the connection alive; handle any client ping
            try:
                msg = await websocket.receive_text()
                if msg == "ping":
                    await websocket.send_text("pong")
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await bridge.remove_client(websocket)


# ---------------------------------------------------------------- REST endpoints

@app.get("/api/v1/sensing/latest")
def get_sensing_latest():
    return bridge.get_latest()


@app.get("/api/v1/nodes")
def get_nodes():
    return {"nodes": bridge.get_nodes()}


# ---------------------------------------------------------------- Recording

@app.post("/api/v1/recording/start")
async def start_recording(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "request body must be JSON"}, status_code=400)
    label = body.get("id") if isinstance(body, dict) else None
    if label not in ("empty", "still", "walking"):
        return JSONResponse({"error": f"unknown label '{label}'"}, status_code=400)
    path = bridge.start_local_recording(label)
    return {"message": f"Recording {label}", "file": path}


@app.post("/api/v1/recording/stop")
async def stop_recording():
    return bridge.stop_local_recording()


# ---------------------------------------------------------------- History

@app.get("/api/history/today")
def get_today():
    return {"data": get_today_history()}


@app.get("/api/history/stats")
def get_stats():
    history = get_today_history()
    occupied_count = sum(1 for h in history if h["is_occupied"])
    total_count = len(history)
    return {
        "total_occupied_time_seconds": occupied_count * 5,
        "total_monitored_time_seconds": total_count * 5,
        "total_events": total_count,
    }


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=4000, reload=True)
