import { CalendarDrawer } from "../components/CalendarDrawer";
import { NewsDrawer } from "../components/NewsDrawer";

/** News and what is coming up, side by side. The two lists are the same ones the drawers used to hold. */
export function News() {
  return (
    <main className="page news-page" id="main">
      <div className="news-cols">
        <NewsDrawer onClose={() => {}} />
        <CalendarDrawer onClose={() => {}} />
      </div>
    </main>
  );
}
