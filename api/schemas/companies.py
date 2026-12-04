from pydantic import BaseModel


class CompanyIn(BaseModel):
    row_number: int
    name: str
    domain: str
    industry: str = ""
    employee_count: int | str | None = None
    annual_revenue: float | str | None = None
    year_founded: int | str | None = None
    city: str = ""
    state: str = ""
    country: str = ""
    company_type: str = ""
    description: str = ""
    linkedin_url: str = ""
    enrichment_source: str = ""


class CompanyResult(BaseModel):
    row_number: int
    status: str  # SUCCESS | FAIL | SKIPPED
    icp_score: float | None = None
    is_qualified: bool | None = None
    error_type: str | None = None
