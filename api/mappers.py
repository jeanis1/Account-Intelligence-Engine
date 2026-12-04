from api.schemas.companies import CompanyIn, CompanyResult



def batch_to_results(batch: list[dict]) -> list[CompanyResult]:
    return [
        CompanyResult(
            row_number=e["row_number"],
            status=e["status"],
            icp_score=e.get("icp_score"),
            is_qualified=e.get("is_qualified"),
            error_type=e.get("error_type"),
        )
        for e in batch
    ]
