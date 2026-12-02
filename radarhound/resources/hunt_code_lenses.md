Look through all eight lenses:

- public surface and screens
- concurrency
- silent success
- input and wire shape
- state bookkeeping
- tests tell the truth
- recurring classes
- contracts and siblings

contracts and siblings: root can be a list where an object is expected; null identity falling through to a weaker match; flag ignoring incompleteness; aggregate success when a sub-write was only logged; entry point that skips a lock; status without deleted / tombstone; related reads needing one snapshot; reservation taken before an eligibility check; value resolved on only one branch; installed state that does not reset the related selection; header read from a different source or moment; failure branch acting without the success path's check (fail-open); message queued just before a close event and torn down by it.
tests tell the truth: a test asserting nothing, mocking the thing under test, or passing for any value; a test that will not compile (an unresolved import, a function used as a type, a missing extension import); but a test the change declares a pin of unchanged behaviour (green on base on purpose) is not a defect for passing on base.
