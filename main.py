import httpx
from jinja2 import Environment, FileSystemLoader
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from deep_translator import GoogleTranslator

API_BASE = "https://clinicaltrials.gov/api/v2"

app = FastAPI(title="ClinicalTrials.gov Searcher")
jinja_env = Environment(loader=FileSystemLoader("templates"), autoescape=True)


def render(name: str, context: dict) -> HTMLResponse:
    template = jinja_env.get_template(name)
    html = template.render(context)
    return HTMLResponse(html)

translator = GoogleTranslator(source="es", target="en")


def translate_query(text: str) -> str:
    if not text or text.strip() == "":
        return text
    try:
        return translator.translate(text.strip())
    except Exception:
        return text.strip()


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return render("index.html", {"request": request, "total_count": 0})


@app.get("/search")
async def search(
    request: Request,
    q: str = Query("", description="Free text search"),
    cond: str = Query("", description="Condition search"),
    status: str = Query("", description="Overall status"),
    geo: str = Query("", description="Geo proximity: lat,lng,dist"),
    page: str = Query("", description="Page token for pagination"),
    pageSize: int = Query(10, description="Results per page"),
    geo_dist: str = Query("100km", description="Geo distance from Santa Fe"),
    sex: str = Query("", description="Sex filter: ALL, MALE, FEMALE"),
    healthy: str = Query("", description="Healthy volunteers: true, false"),
    stdAges: list[str] = Query([], description="Standard age groups"),
    minAge: str = Query("", description="Minimum age"),
    maxAge: str = Query("", description="Maximum age"),
):
    params = {"pageSize": min(pageSize, 100), "format": "json", "countTotal": "true"}
    if page:
        params["pageToken"] = page

    q_native = translate_query(q) if q else ""
    cond_native = translate_query(cond) if cond else ""

    term_parts = []
    if q_native:
        term_parts.append(q_native)
    if cond_native:
        params["query.cond"] = cond_native
    if sex:
        term_parts.append(f"sex: {sex.lower()}")
    if healthy == "true":
        term_parts.append("healthy volunteers")
    if minAge:
        term_parts.append(minAge)
    if maxAge:
        term_parts.append(maxAge)
    for a in stdAges:
        if a:
            term_parts.append(a)

    if term_parts:
        joined = " ".join(term_parts)
        params["query.term"] = joined
        params["query.locn"] = joined

    if status:
        params["filter.overallStatus"] = status
    geo = f"-31.6415591,-60.7015315,{geo_dist}"
    geo_clean = geo.strip().replace(" ", "")
    if not geo_clean.startswith("distance("):
        geo_clean = f"distance({geo_clean})"
    params["filter.geo"] = geo_clean

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{API_BASE}/studies", params=params)
        try:
            data = resp.json()
        except Exception:
            err_msg = resp.text[:200]
            if resp.status_code == 400 and "filter.geo" in err_msg:
                err_msg = "Formato de proximidad geográfica inválido. Usá: lat,lng,dist (ej: 40.4168,-3.7038,100km). Sin espacios."
            return render("index.html", {
                "request": request, "error": f"API error: {err_msg}",
                "results": [], "total_count": 0, "next_token": "", "q": q, "cond": cond, "status": status, "geo_dist": geo_dist,
            })

    studies = data.get("studies", [])
    total_count = data.get("totalCount", 0)
    next_token = data.get("nextPageToken", "")

    results = []
    for s in studies:
        ps = s.get("protocolSection", {})
        im = ps.get("identificationModule", {})
        sm = ps.get("statusModule", {})
        cm = ps.get("conditionsModule", {})
        em = ps.get("eligibilityModule", {})
        om = ps.get("sponsorCollaboratorsModule", {})
        results.append({
            "nctId": im.get("nctId", ""),
            "briefTitle": im.get("briefTitle", ""),
            "officialTitle": im.get("officialTitle", ""),
            "orgFullName": im.get("organization", {}).get("fullName", ""),
            "leadSponsor": om.get("leadSponsor", {}).get("name", ""),
            "status": sm.get("overallStatus", ""),
            "conditions": cm.get("conditions", []),
            "keywords": cm.get("keywords", []),
            "secondaryIds": im.get("secondaryIdInfos", []),
            "eligibilityCriteria": em.get("eligibilityCriteria", ""),
            "healthyVolunteers": em.get("healthyVolunteers"),
            "sex": em.get("sex", ""),
            "minimumAge": em.get("minimumAge", ""),
            "maximumAge": em.get("maximumAge", ""),
            "stdAges": em.get("stdAges", []),
        })

    return render("index.html", {
        "request": request,
        "results": results,
        "total_count": total_count,
        "next_token": next_token,
        "q": q, "cond": cond, "status": status, "geo_dist": geo_dist,
        "sex": sex, "healthy": healthy, "stdAges": stdAges, "minAge": minAge, "maxAge": maxAge,
    })


@app.get("/study/{nct_id}", response_class=HTMLResponse)
async def study_detail(request: Request, nct_id: str):
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{API_BASE}/studies/{nct_id}")
        data = resp.json()

    ps = data.get("protocolSection", {})
    im = ps.get("identificationModule", {})
    sm = ps.get("statusModule", {})
    cm = ps.get("conditionsModule", {})
    em = ps.get("eligibilityModule", {})
    om = ps.get("sponsorCollaboratorsModule", {})
    dm = ps.get("descriptionModule", {})
    desm = ps.get("designModule", {})
    clm = ps.get("contactsLocationsModule", {})

    study = {
        "nctId": im.get("nctId", ""),
        "briefTitle": im.get("briefTitle", ""),
        "officialTitle": im.get("officialTitle", ""),
        "orgFullName": im.get("organization", {}).get("fullName", ""),
        "orgClass": im.get("organization", {}).get("class", ""),
        "leadSponsor": om.get("leadSponsor", {}).get("name", ""),
        "leadSponsorClass": om.get("leadSponsor", {}).get("class", ""),
        "status": sm.get("overallStatus", ""),
        "phase": desm.get("phases", []),
        "studyType": desm.get("studyType", ""),
        "conditions": cm.get("conditions", []),
        "keywords": cm.get("keywords", []),
        "secondaryIds": im.get("secondaryIdInfos", []),
        "eligibilityCriteria": em.get("eligibilityCriteria", ""),
        "healthyVolunteers": em.get("healthyVolunteers"),
        "sex": em.get("sex", ""),
        "minimumAge": em.get("minimumAge", ""),
        "maximumAge": em.get("maximumAge", ""),
        "stdAges": em.get("stdAges", []),
        "briefSummary": dm.get("briefSummary", ""),
        "detailedDescription": dm.get("detailedDescription", ""),
        "enrollment": desm.get("enrollmentInfo", {}).get("count", ""),
        "locations": clm.get("locations", []),
    }

    return render("detail.html", {
        "request": request,
        "s": study,
    })


@app.post("/translate")
async def translate_text(request: Request):
    from pydantic import BaseModel
    class TranslateReq(BaseModel):
        texts: list[str]
    body = await request.json()
    texts = body.get("texts", [])
    result = []
    for t in texts:
        if not t or not t.strip():
            result.append(t)
            continue
        try:
            result.append(GoogleTranslator(source="en", target="es").translate(t.strip()))
        except Exception:
            result.append(t)
    return {"translations": result}
