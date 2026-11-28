import { cloneElement } from "react";
export const Slot = ({ children, ...p }: any) => cloneElement(children, { ...p, ...children.props });
