"""Public non-mutating preflight. A 404 is NOT reservation or trademark clearance."""
import json
import urllib.request
import urllib.error

URLS={
    "PyPI project":"https://pypi.org/pypi/privyrex/json",
    "TestPyPI project":"https://test.pypi.org/pypi/privyrex/json",
    "GitHub account/organization":"https://api.github.com/users/privyrex",
    "GitHub candidate repositories":"https://api.github.com/search/repositories?q=privyrex+in%3Aname",
}


def main():
    blocked=False
    for label,url in URLS.items():
        req=urllib.request.Request(url,headers={"User-Agent":"Privyrex-release-preflight","Accept":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=15) as response:
                obj=json.loads(response.read(2000000))
            if "repositories" in label:
                exact=[r["full_name"] for r in obj.get("items",[]) if r.get("name","").lower()=="privyrex"]
                print(label+":",exact if exact else "no exact names in returned first page")
                print("Repository names are scoped to owners; search is not exhaustive.")
            else:
                print(label+": visible (review ownership)")
                if label=="PyPI project":
                    blocked=True
        except urllib.error.HTTPError as exc:
            if exc.code==404 and "repositories" not in label:
                print(label+": not visible (HTTP 404; not a guarantee of availability)")
            else:
                print(label+": check unavailable (HTTP",exc.code,")")
                blocked=True
        except (OSError,ValueError):
            print(label+": check unavailable")
            blocked=True
    print("Manual: verify registry reservation/ownership, similar names and trademarks before publication.")
    if blocked:
        raise SystemExit("NAME PRECHECK INCOMPLETE OR CONFLICT: review before publishing.")
    print("PUBLIC NAME PRECHECK COMPLETED; no name reserved.")


if __name__=="__main__":
    main()
