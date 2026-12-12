"""Destinations the surge simulator covers, with their demand-proxy article and country.

The demand proxy is daily English Wikipedia page views of the destination city's article:
real, long, public interest data. It measures interest, not bookings.
"""
ORIGINS = {"BOM": "Mumbai", "DEL": "Delhi", "BLR": "Bengaluru", "MAA": "Chennai", "HYD": "Hyderabad"}

# IATA code -> (city name, Wikipedia article title, ISO country code for holidays)
DESTINATIONS = {
    "DXB": ("Dubai", "Dubai", "AE"),
    "LHR": ("London", "London", "GB"),
    "SIN": ("Singapore", "Singapore", "SG"),
    "BKK": ("Bangkok", "Bangkok", "TH"),
    "JFK": ("New York", "New_York_City", "US"),
    "DOH": ("Doha", "Doha", "QA"),
    "FRA": ("Frankfurt", "Frankfurt", "DE"),
    "SFO": ("San Francisco", "San_Francisco", "US"),
    "KUL": ("Kuala Lumpur", "Kuala_Lumpur", "MY"),
    "AMS": ("Amsterdam", "Amsterdam", "NL"),
    "SYD": ("Sydney", "Sydney", "AU"),
    "MEL": ("Melbourne", "Melbourne", "AU"),
    "HKG": ("Hong Kong", "Hong_Kong", "HK"),
    "NRT": ("Tokyo", "Tokyo", "JP"),
    "ICN": ("Seoul", "Seoul", "KR"),
    "CDG": ("Paris", "Paris", "FR"),
    "YYZ": ("Toronto", "Toronto", "CA"),
    "JED": ("Jeddah", "Jeddah", "SA"),
    "CMB": ("Colombo", "Colombo", "LK"),
    "MNL": ("Manila", "Manila", "PH"),
    "CGK": ("Jakarta", "Jakarta", "ID"),
    "SGN": ("Ho Chi Minh City", "Ho_Chi_Minh_City", "VN"),
}

HISTORY_START = "2022-01-01"


def route_pairs():
    return [(origin, dest) for origin in ORIGINS for dest in DESTINATIONS]
