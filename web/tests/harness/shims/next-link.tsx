export default function Link({ href, children, ...p }: any) { return <a href={`#${href}`} {...p}>{children}</a>; }
