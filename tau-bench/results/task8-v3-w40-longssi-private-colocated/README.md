# long-ssi at private on fixture version 3: where the rest came from

long-ssi, 40 workers x 4 requests, private (no request shares a row with
another), d = 1 s, seed 0, fixture version 3, client beside the server:
the run of `task8-v3-w40-colocated` again, with `task8_locks` recording per
object (relation, page or tuple) how many transactions hold it.

Result: 37.9 s, 65 serialization failures, all retried to the same results.

Peak holders of one object, over the samples:

| index | objects locked (peak) | holders of one object (peak) | written by every booking |
|---|---|---|---|
| reservations_pkey | 4 pages | 71 | yes: the leaf page all 160 booking IDs go to |
| reservations_user_id (hash, 64 buckets) | 47 bucket pages | 6 | yes |
| booking_audit_booking_id_hash (64 buckets) | 44 bucket pages | 4 | yes |
| users_pkey, user_saved_passengers_pkey | 1 page | 86 | no |

Why reservations_pkey: inserting a reservation's flights, passengers and
payments checks their foreign key, a lookup of the new reservation ID in
reservations, and in SERIALIZABLE that lookup takes predicate locks. In
one transaction, inserting a reservation and then a reservation_payments
row left an SIRead lock on reservations_pkey's page holding the booking
IDs (the past reservations' IDs, which get_reservation_details reads, are
on other leaf pages). Every booking reads that page and inserts into it,
as booking_audit's btree did in version 2. A hash index on
reservations.reservation_id takes the lookup instead; the planner chooses
it with or without statistics.

With 64 buckets, about 80 transactions holding read locks at once (a
committed transaction's locks stay while the transactions that overlapped
it run) put another holder on a booking's bucket about 70% of the time.
Fixture version 4 gives every hash index 1024 buckets or more.
