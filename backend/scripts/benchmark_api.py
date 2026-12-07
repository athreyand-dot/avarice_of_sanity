import argparse
import asyncio
import math
import statistics
import time
import uuid
from datetime import datetime, timezone

import httpx


def percentile(samples: list[float], value: float) -> float:
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(value * len(ordered)) - 1)]


def report_samples(label: str, samples: list[float], concurrency: int) -> None:
    if not samples:
        return
    print(
        f"endpoint={label} requests={len(samples)} concurrency={concurrency} "
        f"p50_ms={statistics.median(samples):.2f} p95_ms={percentile(samples, 0.95):.2f} "
        f"min_ms={min(samples):.2f} max_ms={max(samples):.2f}"
    )


async def benchmark(base_url: str, requests: int, concurrency: int, evaluation_samples: int) -> None:
    timeout = httpx.Timeout(30.0)
    async with httpx.AsyncClient(base_url=base_url, timeout=timeout) as client:
        suffix = uuid.uuid4().hex[:12]
        email = f"bench-{suffix}@example.com"
        registration = await client.post(
            "/api/auth/register",
            json={"email": email, "username": f"bench-{suffix}", "password": "BenchmarkPass123!"},
        )
        registration.raise_for_status()
        login = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "BenchmarkPass123!"},
        )
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        async def sample(path: str) -> float:
            started = time.perf_counter()
            response = await client.get(path, headers=headers)
            elapsed_ms = (time.perf_counter() - started) * 1000
            response.raise_for_status()
            return elapsed_ms

        async def concurrent_samples(path: str) -> list[float]:
            semaphore = asyncio.Semaphore(concurrency)

            async def bounded_sample() -> float:
                async with semaphore:
                    return await sample(path)

            return await asyncio.gather(*(bounded_sample() for _ in range(requests)))

        retrieval = await concurrent_samples("/api/submissions")
        report_samples("GET /api/submissions", retrieval, concurrency)
        paginated_retrieval = await concurrent_samples("/api/submissions?limit=100&offset=0")
        report_samples("GET /api/submissions?limit=100", paginated_retrieval, concurrency)

        now = datetime.now(timezone.utc)
        daily = await concurrent_samples(f"/api/reports/daily?date={now.date().isoformat()}")
        report_samples("GET /api/reports/daily", daily, concurrency)
        monthly = await concurrent_samples(f"/api/reports/monthly?month={now:%Y-%m}")
        report_samples("GET /api/reports/monthly", monthly, concurrency)

        evaluation_latencies = []
        for sample_index in range(evaluation_samples):
            submission = await client.post(
                "/api/submissions",
                headers=headers,
                json={
                    "title": f"Benchmark evaluation {sample_index + 1}",
                    "work_type": "text",
                    "content_text": "The goal is clear and supported by two specific details.",
                },
            )
            submission.raise_for_status()
            started = time.perf_counter()
            review = await client.post(
                f"/api/submissions/{submission.json()['id']}/review",
                headers=headers,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            review.raise_for_status()
            evaluation_latencies.append(elapsed_ms)
        report_samples("POST /api/submissions/{id}/review (text provider)", evaluation_latencies, 1)

        if evaluation_samples:
            submission_id = submission.json()["id"]
            detail = await concurrent_samples(f"/api/submissions/{submission_id}")
            report_samples("GET /api/submissions/{id}", detail, concurrency)
            workflow = await concurrent_samples(f"/api/submissions/{submission_id}/workflow")
            report_samples("GET /api/submissions/{id}/workflow", workflow, concurrency)

        await client.post("/api/auth/logout", headers=headers)


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure authenticated API request latency.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument(
        "--evaluation-samples",
        type=int,
        default=0,
        help="Number of live text-provider evaluations (may incur provider usage); default: 0",
    )
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1 or args.evaluation_samples < 0:
        parser.error("--requests and --concurrency must be positive; --evaluation-samples cannot be negative")
    asyncio.run(benchmark(args.base_url, args.requests, args.concurrency, args.evaluation_samples))


if __name__ == "__main__":
    main()
