import os
import json
import uvicorn
from datetime import datetime, timedelta
from typing import Optional
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import anthropic

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

templates = Jinja2Templates(directory=".")

def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else []

def save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass

def calculate_system_size(monthly_kwh):
    """Calculate recommended solar system size based on usage"""
    annual_kwh = monthly_kwh * 12
    # California gets ~5.5 peak sun hours/day on average
    daily_production_needed = annual_kwh / 365
    system_size_kw = daily_production_needed / 5.5
    return round(system_size_kw, 1)

def get_equipment_recommendation(system_size_kw):
    """Get equipment based on system size"""
    equipment = load_json("data/equipment.json", [])
    if not equipment:
        return {"panels": "SunPower Maxeon 3", "inverter": "SolarEdge SE7600H"}
    
    panels = [e for e in equipment if e.get("type") == "panel"]
    inverters = [e for e in equipment if e.get("type") == "inverter"]
    
    if panels and inverters:
        return {
            "panels": panels[0]["brand"] + " " + panels[0]["model"],
            "inverter": inverters[0]["brand"] + " " + inverters[0]["model"]
        }
    
    return {"panels": "Premium Solar Panel", "inverter": "String Inverter"}

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})

@app.post("/generate-proposal")
async def generate_proposal(
    customer_name: str = Form(...),
    address: str = Form(...),
    monthly_kwh: float = Form(...),
    current_bill: float = Form(...),
    roof_area: Optional[str] = Form("800"),
    roof_type: Optional[str] = Form("Composite Shingle")
):
    if not customer_name.strip() or monthly_kwh <= 0:
        raise HTTPException(status_code=400, detail="Invalid input data")
    
    # Calculate system specifications
    system_size_kw = calculate_system_size(monthly_kwh)
    equipment = get_equipment_recommendation(system_size_kw)
    
    # Load proposal template
    template = load_json("data/proposal_template.json", {})
    
    # Prepare data for Claude
    proposal_data = {
        "customer_name": customer_name,
        "address": address,
        "monthly_usage_kwh": monthly_kwh,
        "current_monthly_bill": current_bill,
        "recommended_system_size_kw": system_size_kw,
        "roof_area_sqft": roof_area,
        "roof_type": roof_type,
        "equipment": equipment,
        "cost_per_watt": 3.20,  # Industry average
        "template_structure": template
    }
    
    system_prompt = """You are a solar proposal expert for Prime Home Solutions. Generate a professional solar proposal using the provided customer data and equipment specifications.

Structure your response as a complete proposal with these sections:
1. EXECUTIVE SUMMARY - Key benefits and system overview
2. SYSTEM SPECIFICATIONS - Size, equipment, production estimates  
3. COST BREAKDOWN - Itemized costs, incentives, net cost
4. SAVINGS PROJECTION - Monthly/annual savings over 25 years
5. FINANCING OPTIONS - Cash, loan, and lease options
6. INSTALLATION TIMELINE - 6-8 week process breakdown
7. WARRANTIES & SERVICE - Equipment and workmanship coverage

Use professional formatting with clear sections. Calculate realistic savings based on the customer's current bill. Include federal tax credit (30%) and estimate annual production based on California solar irradiance (~5.5 peak sun hours/day)."""

    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        message = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
            max_tokens=2000,
            system=system_prompt,
            messages=[{
                "role": "user", 
                "content": f"Generate a solar proposal for this customer data: {json.dumps(proposal_data, indent=2)}"
            }]
        )
        
        proposal_text = message.content[0].text
        
        return {
            "success": True,
            "proposal": proposal_text,
            "system_specs": {
                "size_kw": system_size_kw,
                "estimated_annual_production": system_size_kw * 365 * 5.5,
                "equipment": equipment,
                "gross_cost": system_size_kw * 1000 * 3.20,
                "net_cost_after_tax_credit": system_size_kw * 1000 * 3.20 * 0.7
            }
        }
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI proposal generation failed: {str(e)}")

@app.get("/api/projects")
async def get_projects():
    projects = load_json("data/projects.json", [])
    return {"projects": projects}

@app.post("/api/projects")
async def add_project(
    customer_name: str = Form(...),
    address: str = Form(...),
    system_size_kw: float = Form(...),
    deal_amount: float = Form(...)
):
    projects = load_json("data/projects.json", [])
    
    new_project = {
        "id": len(projects) + 1,
        "customer_name": customer_name,
        "address": address,
        "system_size_kw": system_size_kw,
        "project_stage": "Lead",
        "deal_amount": deal_amount,
        "created_date": datetime.now().isoformat(),
        "equipment_type": "Premium"
    }
    
    projects.append(new_project)
    save_json("data/projects.json", projects)
    
    return {"success": True, "project": new_project}

@app.get("/api/lead-analysis")
async def get_lead_analysis():
    projects = load_json("data/projects.json", [])
    
    # Calculate metrics
    total_pipeline_value = sum(p.get("deal_amount", 0) for p in projects)
    avg_deal_size = total_pipeline_value / max(len(projects), 1)
    
    # Lead source cost comparison (mock data)
    lead_sources = [
        {"source": "Door-to-Door", "cost_per_lead": 45, "close_rate": 0.12, "cost_per_sale": 375},
        {"source": "Google Ads", "cost_per_lead": 120, "close_rate": 0.08, "cost_per_sale": 1500},
        {"source": "Facebook Ads", "cost_per_lead": 85, "close_rate": 0.06, "cost_per_sale": 1417},
        {"source": "Referrals", "cost_per_lead": 25, "close_rate": 0.35, "cost_per_sale": 71},
        {"source": "AI Voice Agent", "cost_per_lead": 8, "close_rate": 0.18, "cost_per_sale": 44}
    ]
    
    return {
        "pipeline_metrics": {
            "total_projects": len(projects),
            "total_pipeline_value": total_pipeline_value,
            "avg_deal_size": round(avg_deal_size, 2)
        },
        "lead_sources": lead_sources
    }

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)