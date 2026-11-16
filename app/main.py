from fastapi import FastAPI

#Creating the application
app = FastAPI(
    title="datagate",
    description="Data ingestion gateway with contract validation",
)

#Creating the health endpoint
@app.get("/health") #Decorator. ells FastAPI to execute the health() function when someone sends a GET request to /health
def health():
    return {"status": "ok"}

@app.get("/version")
def version():
    return { "name": "datagate",  "version": "0.1.0"}