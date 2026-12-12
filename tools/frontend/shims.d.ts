declare module 'react' {
  export type ComponentType<P = any> = ((props: P) => unknown) | (new (props: P, ...args: any[]) => unknown);
  export function createElement<P>(
    type: string | ComponentType<P>,
    props?: P | null,
    ...children: unknown[]
  ): unknown;
}

declare module 'react-dom/client' {
  export interface Root {
    render(children: unknown): void;
    unmount(): void;
  }
  export function createRoot(container: Element): Root;
}

declare module '*.css';
