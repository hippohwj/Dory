from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.tools import AirlineTools
from tau2.domains.airline.utils import AIRLINE_DB_PATH
from copy import deepcopy




BASE_DB = FlightDB.load(AIRLINE_DB_PATH)


def fresh_tau_state() -> FlightDB:
    return deepcopy(BASE_DB)
# db = FlightDB.load(AIRLINE_DB_PATH)
# tools = AirlineTools(db)

# reservation = tools.get_reservation_details("M05KNL")

# print(reservation)
# flight = db.flights["HAT110"]
# print("\n=== HAT110 ===")
# print(flight)

# print("\n=== HAT110 on 2024-05-24 ===")
# print(flight.dates["2024-05-24"])

# db2 = deepcopy(db)
# db2.flights["HAT110"].dates["2024-05-24"].prices["economy"] = 1

# print("S0:", db.flights["HAT110"].dates["2024-05-24"].prices["economy"])
# print("S1:", db2.flights["HAT110"].dates["2024-05-24"].prices["economy"])
s0 = fresh_tau_state()
s1 = fresh_tau_state()

s1.flights["HAT110"].dates["2024-05-24"].prices["economy"] = 1

print("S0:", s0.flights["HAT110"].dates["2024-05-24"].prices["economy"])
print("S1:", s1.flights["HAT110"].dates["2024-05-24"].prices["economy"])