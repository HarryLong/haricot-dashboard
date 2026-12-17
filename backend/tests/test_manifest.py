"""Web app manifest: named and iconed per hostname."""


def test_manifest_per_side(client):
    r = client.get("/manifest.webmanifest", headers={"host": "diabetes.haricot.dev"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    body = r.json()
    assert body["name"] == "Diabetes" and body["display"] == "standalone"
    assert {i["src"] for i in body["icons"]} == {
        "/icons/diabetes-192.png",
        "/icons/diabetes-512.png",
    }

    fitness = client.get("/manifest.webmanifest", headers={"host": "fitness.haricot.dev"}).json()
    assert fitness["name"] == "Fitness"
    assert fitness["icons"][0]["src"].startswith("/icons/fitness-")

    cheese = client.get("/manifest.webmanifest", headers={"host": "cheese.haricot.dev"}).json()
    assert cheese["name"] == "Cheese"
    assert cheese["icons"][0]["src"].startswith("/icons/cheese-")
