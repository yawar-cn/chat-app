from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers.messages import router as message_router
from app.ws_manager import websocket_router

app = FastAPI(title="Chat Backend with Threads")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(message_router, prefix="/messages", tags=["Messages"])
app.include_router(websocket_router)

@app.get("/")
def root():
    return {"message": "Chat backend is running"}
