import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { BRAND_NAME, BASED_ON, PRODUCT_NAME } from '../brand';
import { Icon, Logo } from './Icon';

export function Brand({ to = '/' }: { to?: string }) {
  return (
    <Link to={to} className="brand" aria-label={`${BRAND_NAME} ${PRODUCT_NAME} home`}>
      <Logo size={28} />
      <span className="brand-name">{BRAND_NAME}</span>
    </Link>
  );
}

export function PageHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="page-header">
      <div className="brand-row">
        <Brand />
        <span className="oss-pill">{PRODUCT_NAME}</span>
      </div>
      <div className="spacer" />
      {children}
      <nav aria-label="Project links" className="page-links">
        <a href="/" className="page-link">
          <Icon name="home" small />
          Main site
        </a>
        <Link to="/help" className="page-link">
          <Icon name="help" small />
          Help
        </Link>
        <Link to="/about" className="page-link">
          <Icon name="info" small />
          About
        </Link>
      </nav>
    </header>
  );
}

export function PageFooter() {
  return (
    <footer className="page-footer">
      <span>{PRODUCT_NAME} by {BRAND_NAME}. Built on {BASED_ON}, used with permission.</span>
      <div className="spacer" />
      <span>Your designs live in this browser. Export a .json backup from any project.</span>
    </footer>
  );
}
