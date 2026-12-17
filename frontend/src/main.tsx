import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Link, NavLink, Outlet, RouterProvider, ScrollRestoration, createBrowserRouter } from "react-router-dom";
import { CheckText } from "./CheckText";
import { Home } from "./Home";
import { LabPage } from "./Lab";
import { Product } from "./Product";
import { Reviewer } from "./Reviewer";
import { SiteStatus } from "./Status";
import "./styles.css";

function Layout() {
  const tab = ({ isActive }: { isActive: boolean }) =>
    isActive ? "underline decoration-2 underline-offset-8" : "text-muted hover:text-ink";
  return (
    <div className="night flex min-h-screen flex-col">
      <nav className="wrap relative z-20 flex flex-wrap items-center gap-x-7 gap-y-2 py-5">
        <Link to="/" className="mr-auto flex items-baseline gap-4">
          <span className="title text-lg !tracking-normal">SATURN</span>
          <span className="hidden text-sm text-muted lg:inline">Sentiment Analysis, Trust and Understanding for Review Networks</span>
        </Link>
        <NavLink to="/" end className={tab}>Products</NavLink>
        <NavLink to="/check" className={tab}>Check one review</NavLink>
        <NavLink to="/lab" className={tab}>Lab</NavLink>
        <SiteStatus />
      </nav>
      <main className="flex flex-1 flex-col"><Outlet /></main>
      <ScrollRestoration />
    </div>
  );
}

const NotFound = () => (
  <p className="wrap py-16">This page does not exist. <Link className="link" to="/">Go to products</Link></p>
);

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Home /> },
      { path: "/products/:id", element: <Product /> },
      { path: "/reviewers/:hash", element: <Reviewer /> },
      { path: "/check", element: <CheckText /> },
      { path: "/lab", element: <LabPage /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
