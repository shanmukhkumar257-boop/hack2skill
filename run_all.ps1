# Run offline pytest suite and launch both FastAPI backend (port 8000) and Vite frontend (port 5173)
$ErrorActionPreference = "Stop"

Write-Host "Running backend pytest suite..." -ForegroundColor Cyan
& "backend\.venv\Scripts\python.exe" -m pytest backend\tests\test_api.py -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
$backend = Start-Process -FilePath "backend\.venv\Scripts\python.exe" -ArgumentList "-m", "uvicorn", "backend.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000" -PassThru

try {
    Write-Host "Starting Vite React frontend on http://localhost:5173 ..." -ForegroundColor Green
    npm --prefix frontend run dev
} finally {
    if ($backend -and -not $backend.HasExited) {
        Stop-Process -Id $backend.Id -Force
    }
}
