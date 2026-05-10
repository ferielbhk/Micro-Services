import consul
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

app = FastAPI(title="API Gateway")
REQUEST_TIMEOUT = 10.0
HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


def get_service_url(service_name: str) -> str:
    """Interroge Consul pour obtenir l'URL d'un service en etat passing."""
    try:
        c = consul.Consul(host="consul", port=8500)
        _, services = c.health.service(service_name, passing=True)
    except Exception as exc:  
        raise HTTPException(status_code=503, detail="Consul unavailable") from exc

    if not services:
        raise HTTPException(status_code=503, detail=f"Service '{service_name}' unavailable")

    svc = services[0]["Service"]
    return f"http://{svc['Address']}:{svc['Port']}"


async def forward_request(request: Request, base_url: str) -> Response:
    """Transfere la requete vers le service cible et retourne la reponse."""
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        url = f"{base_url}{request.url.path}"
        if request.url.query:
            url += f"?{request.url.query}"

        body = await request.body()
        headers = dict(request.headers)
        headers.pop("host", None)

        try:
            resp = await client.request(
                method=request.method,
                url=url,
                headers=headers,
                content=body,
            )
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail=f"Upstream request failed: {exc}") from exc

        response_headers = {
            key: value
            for key, value in resp.headers.items()
            if key.lower() not in HOP_BY_HOP_HEADERS
        }

        return Response(
            content=resp.content,
            status_code=resp.status_code,
            headers=response_headers,
        )


@app.get("/")
def root():
    return {"gateway": "ok"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.api_route("/auth", methods=["GET", "POST"])
@app.api_route("/auth/{path:path}", methods=["GET", "POST"])
async def auth_proxy(path: str = "", request: Request = None):
    """Signup / Signin -> user-service"""
    base_url = get_service_url("user-service")
    return await forward_request(request, base_url)


@app.api_route("/users", methods=["GET", "POST", "PUT", "DELETE"])
@app.api_route("/users/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def user_proxy(path: str = "", request: Request = None):
    """CRUD utilisateurs -> user-service"""
    base_url = get_service_url("user-service")
    return await forward_request(request, base_url)


@app.api_route("/reservations", methods=["GET", "POST", "PUT", "DELETE"])
@app.api_route("/reservations/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def reservation_proxy(path: str = "", request: Request = None):
    """CRUD reservations -> reservation-service"""
    base_url = get_service_url("reservation-service")
    return await forward_request(request, base_url)


@app.api_route("/payments", methods=["GET", "POST", "PUT", "DELETE"])
@app.api_route("/payments/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def payment_proxy(path: str = "", request: Request = None):
    """Paiements + webhook Stripe -> payment-service"""
    base_url = get_service_url("payment-service")
    return await forward_request(request, base_url)
