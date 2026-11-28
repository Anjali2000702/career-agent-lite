from ingestion.run import collect_jobs, load_companies

GH_JOB = {
    "id": 1,
    "title": "Software Engineer",
    "company_name": "acme",
    "location": {"name": "Pune"},
    "absolute_url": "https://acme.example/1",
    "content": "",
}
SALES_JOB = {**GH_JOB, "id": 2, "title": "Account Executive"}


def test_companies_file_is_valid():
    companies = load_companies()
    assert companies, "companies.toml should list at least one company"
    for company in companies:
        assert company["source"] in {"greenhouse", "lever"}
        assert company["board"] and company["name"]


def test_keeps_tech_jobs_uses_display_name_and_dedupes(fake_client):
    client = fake_client({"/v1/boards/acme/jobs": (200, {"jobs": [GH_JOB, SALES_JOB, GH_JOB]})})
    companies = [{"source": "greenhouse", "board": "acme", "name": "Acme Inc"}]

    jobs, failed = collect_jobs(companies, client)

    assert [job.title for job in jobs] == ["Software Engineer"]  # sales dropped, duplicate merged
    assert jobs[0].company == "Acme Inc"
    assert failed == []


def test_one_failing_company_does_not_stop_the_rest(fake_client):
    client = fake_client(
        {
            "/v1/boards/broken/jobs": (500, {"error": "down"}),
            "/v1/boards/acme/jobs": (200, {"jobs": [GH_JOB]}),
        }
    )
    companies = [
        {"source": "greenhouse", "board": "broken", "name": "Broken Co"},
        {"source": "greenhouse", "board": "acme", "name": "Acme Inc"},
    ]

    jobs, failed = collect_jobs(companies, client)

    assert failed == ["Broken Co"]
    assert len(jobs) == 1
