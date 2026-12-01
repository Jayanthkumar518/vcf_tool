import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database import connection
from app.handler.auth_handler import router as auth_router
from app.handler.civic_handler import router as civic_router
from app.handler.vcf_handler import router as vcf_router

load_dotenv()

active_schema = connection.init_db()

app = FastAPI(title="VCF Genomic & CIViC Clinical Analyzer")

cors_origins = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(vcf_router)
app.include_router(civic_router)


@app.get("/")
def root():
    return {
        "status": "online",
        "service": "VCF Genomic & CIViC Clinical Analyzer API",
        "database_engine": "postgresql" if connection.IS_POSTGRES else "sqlite",
        "schema_version": connection.ACTIVE_SCHEMA_VERSION,
        "docs_url": "/docs",
    }


@app.get("/health")
def health_check():
    """Health check endpoint monitored by Docker Compose."""
    return {
        "status": "healthy",
        "database": "postgresql" if connection.IS_POSTGRES else "sqlite",
        "schema_version": connection.ACTIVE_SCHEMA_VERSION,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend:app", host="0.0.0.0", port=int(os.environ.get("BACKEND_PORT", 8000)), reload=True)
