import Link from 'next/link';

export function Brand() {
  return (
    <Link href="/" className="brand">
      <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#3B4BDB" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M6 3h9l4 4v14H6z" />
        <path d="M9 12h7M9 16h5" />
      </svg>
      Kali
    </Link>
  );
}
