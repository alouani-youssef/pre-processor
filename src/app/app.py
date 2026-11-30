import os
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

app = FastAPI(title="pre-processor")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "3000"))
    uvicorn.run("app.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
