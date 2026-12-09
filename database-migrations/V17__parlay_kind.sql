-- A saved bet is a parlay (many legs, added one by one) or a single (exactly one leg, saved in one step).
-- A single is a parlay row with kind 'single', so grading, odds and the accuracy report work for both;
-- its odds are its leg's odds (kept the same on both rows by the server).
ALTER TABLE parlay ADD COLUMN kind TEXT NOT NULL DEFAULT 'parlay' CHECK (kind IN ('parlay', 'single'));
