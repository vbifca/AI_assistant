import uvicorn


if __name__ == "__main__":
    uvicorn.run("assistant_orchestrator.app:app", host="0.0.0.0", port=8080)

