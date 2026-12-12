"""Running-app smoke check for the surge simulator (read-only; backend on :8001, frontend on :5174).

    .\\venv\\Scripts\\python.exe tests\\smoke_live.py
"""
import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8001", timeout=30) as client:
        status = client.get("/api/surge/status").json()
        assert status["model"]["model"] == "amazon/chronos-2", status
        assert status["destinations"] > 0, "Wait for the first surge forecast to finish"
        print("Forecasts:", status["destinations"], "destinations, generated", status["generated_at"])

        routes = client.get("/api/surge/routes").json()
        assert len(routes["origins"]) == 5 and routes["destinations"]
        for origin in routes["origins"]:
            view = client.get(f"/api/surge/{origin['code']}/DXB").json()
            calendar = view["surge_calendar"]
            assert calendar and all(0.75 <= quote["multiplier"] <= 2.5 for quote in calendar)
            assert all(q["multiplier_low"] <= q["multiplier"] <= q["multiplier_high"] for q in calendar)
            curve = view["booking_curve"]
            assert curve[0]["days_before"] == 60 and curve[-1]["days_before"] == 0
            print(origin["code"], "-> DXB: peak", view["peak_departure"]["departure"],
                  "cheapest", view["cheapest_departure"]["departure"], view["cheapest_departure"]["price_inr"])

        chosen = calendar[5]["departure"]
        assert client.get(f"/api/surge/BOM/DXB?departure={chosen}").json()["selected_departure"] == chosen
        assert client.get("/api/surge/BOM/XXX").status_code == 404
        assert client.get("/api/surge/BOM/DXB?departure=tomorrow").status_code == 422

    proxy = httpx.get("http://127.0.0.1:5174/api/surge/status", timeout=10)
    assert proxy.status_code == 200, "Vite proxy did not reach the backend"
    print("Surge smoke check passed.")


if __name__ == "__main__":
    main()
