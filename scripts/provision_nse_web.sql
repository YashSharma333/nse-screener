-- Provision the strictly scoped MySQL user for web auth, saved scans, and watchlists (Phase 2).
-- Run manually as MySQL root AFTER alembic upgrade head (replace WEB_PASSWORD before running).
-- Never commit real passwords.
--
-- Security invariant (Decisions 19 & 21):
--   nse_web has ZERO privileges on market tables (daily_prices, securities, adj_factors,
--   corporate_actions, benchmark_prices, jump_flags, symbol_changes, index_membership).

CREATE USER IF NOT EXISTS 'nse_web'@'localhost' IDENTIFIED BY 'WEB_PASSWORD';

GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.users TO 'nse_web'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.user_scans TO 'nse_web'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.user_watchlists TO 'nse_web'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.backtest_jobs TO 'nse_web'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON nse_screener.user_strategies TO 'nse_web'@'localhost';

FLUSH PRIVILEGES;

-- Verification (must succeed for user tables and fail with ER_TABLEACCESS_DENIED_ERROR for market):
-- SHOW GRANTS FOR 'nse_web'@'localhost';
-- mysql -u nse_web -p -D nse_screener -e "SELECT COUNT(*) FROM users;"
-- mysql -u nse_web -p -D nse_screener -e "SELECT COUNT(*) FROM daily_prices;"  -- expected: DENIED
