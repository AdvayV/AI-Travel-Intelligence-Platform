import React, { useState } from 'react';
import TopBar from './components/TopBar';
import useAgent from './hooks/useAgent';
import BookingDashboard from './pages/BookingDashboard';
import PolicyGraphPage from './pages/PolicyGraphPage';
import SurgePage from './pages/SurgePage';

export default function App() {
  const [activeTab, setActiveTab] = useState('booking');
  const agentProps = useAgent();

  return (
    <div className="flex min-h-screen flex-col bg-bg text-text-primary antialiased">
      <TopBar onNewBooking={agentProps.reset} activeTab={activeTab} setActiveTab={setActiveTab} />
      {activeTab === 'surge' ? <SurgePage /> : activeTab === 'booking' ? <BookingDashboard {...agentProps} /> : <PolicyGraphPage />}
    </div>
  );
}
