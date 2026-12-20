import os, uuid, json
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
DATA = Path(os.getenv("DATA_DIR", "/data"))
UPLOADS, JOBS = DATA / "uploads", DATA / "jobs"
UPLOADS.mkdir(parents=True, exist_ok=True)
JOBS.mkdir(parents=True, exist_ok=True)
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(2 * 1024 * 1024 * 1024)))

app = FastAPI(title="PROJECT DEMO API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class Options(BaseModel):
    game: str = Field(pattern="^(csgo|cs2)$")
    mode: str = Field(default="auto", pattern="^(auto|kills|manual|rounds)$")
    fov: int = Field(default=100, ge=70, le=120)
    width: int = Field(default=1920, ge=640, le=3840)
    height: int = Field(default=1080, ge=360, le=2160)
    fps: int = Field(default=60, ge=24, le=120)

def get_job(job_id):
    p = JOBS / f"{job_id}.json"
    if not p.exists(): raise HTTPException(404, "Задача не найдена")
    return json.loads(p.read_text("utf-8"))

@app.get("/api/health")
def health():
    return {"status":"ok","service":"PROJECT DEMO","renderer":"not_configured"}

@app.post("/api/jobs")
async def create_job(demo: UploadFile = File(...), game: str = Form("csgo"),
                     mode: str = Form("auto"), fov: int = Form(100),
                     width: int = Form(1920), height: int = Form(1080), fps: int = Form(60)):
    opts = Options(game=game, mode=mode, fov=fov, width=width, height=height, fps=fps)
    if not demo.filename or not demo.filename.lower().endswith(".dem"):
        raise HTTPException(400, "Нужен файл .dem")
    job_id = uuid.uuid4().hex
    dest = UPLOADS / f"{job_id}.dem"
    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await demo.read(1024*1024):
                size += len(chunk)
                if size > MAX_BYTES: raise HTTPException(413, "Файл слишком большой")
                out.write(chunk)
        if not dest.read_bytes()[:8].startswith(b"HL2DEMO"):
            raise HTTPException(400, "Файл не похож на Source demo")
        job = {"id":job_id,"filename":Path(demo.filename).name,"size_bytes":size,
               "created_at":datetime.now(timezone.utc).isoformat(),"status":"uploaded",
               "message":"Демка принята. Ожидается подключение render-worker.",
               "options":opts.model_dump(),"download_url":None}
        (JOBS/f"{job_id}.json").write_text(json.dumps(job,ensure_ascii=False,indent=2),"utf-8")
        return job
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await demo.close()

@app.get("/api/jobs/{job_id}")
def job_status(job_id: str): return get_job(job_id)

@app.get("/api/jobs/{job_id}/download")
def download(job_id: str):
    get_job(job_id)
    p = DATA / "renders" / f"{job_id}.mp4"
    if not p.exists(): raise HTTPException(409,"Видео ещё не создано: render-worker не подключён")
    return FileResponse(p,media_type="video/mp4",filename=f"project-demo-{job_id[:8]}.mp4")

app.mount("/",StaticFiles(directory=ROOT/"frontend",html=True),name="frontend")
