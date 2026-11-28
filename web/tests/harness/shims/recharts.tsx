const box = (name: string) => ({ children, data }: any) => <div data-recharts={name} data-points={data?.length}>{children}</div>;
export const ResponsiveContainer = box("container"), BarChart = box("bar-chart");
export const Bar = () => null, CartesianGrid = () => null, Legend = () => null, ReferenceLine = () => null,
  Tooltip = () => null, XAxis = () => null, YAxis = () => null;
