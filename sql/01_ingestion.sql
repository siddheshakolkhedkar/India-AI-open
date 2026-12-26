CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS clean;
CREATE SCHEMA IF NOT EXISTS analytics;

-- The pipeline sets raw_dir to the absolute source directory.
-- Use a NUL marker so empty fields stay empty strings.
CREATE OR REPLACE TABLE raw.orders AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/orders.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.customers AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/customers.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.stores AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/stores.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.riders AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/riders.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.experiment_assignment AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/experiment_assignment.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.rider_costs AS
SELECT * FROM read_csv(getvariable('raw_dir') || '/cost_rider_by_hour.csv',
    header = true, all_varchar = true, nullstr = chr(0));

CREATE OR REPLACE TABLE raw.cost_sheet AS
SELECT * FROM read_json_auto(getvariable('raw_dir') || '/cost_sheet.json');
