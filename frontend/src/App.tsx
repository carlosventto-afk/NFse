import { BrowserRouter, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { AuthProvider } from "./context/AuthContext";
import RotaProtegida from "./components/RotaProtegida";
import Layout from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import EsqueciSenhaPage from "./pages/EsqueciSenhaPage";
import RedefinirSenhaPage from "./pages/RedefinirSenhaPage";
import SelecionarEmpresaPage from "./pages/SelecionarEmpresaPage";
import AdminPlataformaPage from "./pages/AdminPlataformaPage";
import AceitarConvitePage from "./pages/AceitarConvitePage";
import CadastroEmpresaPage from "./pages/CadastroEmpresaPage";
import EditarEmpresaPage from "./pages/EditarEmpresaPage";
import ClientesPage from "./pages/ClientesPage";
import ImportarCsvPage from "./pages/ImportarCsvPage";
import GestaoNotasPage, { RedirecionarParaNotas } from "./pages/GestaoNotasPage";
import EmissaoAvulsaPage from "./pages/EmissaoAvulsaPage";
import PainelPage from "./pages/PainelPage";
import MonitorNfsePage from "./pages/MonitorNfsePage";
import FormasPagamentoPage from "./pages/FormasPagamentoPage";
import NfstockPage from "./pages/NfstockPage";
import DocumentosEntradaPage from "./pages/DocumentosEntradaPage";
import ConfirmarDestinatarioPage from "./pages/ConfirmarDestinatarioPage";
import PedidosServicoPage from "./pages/PedidosServicoPage";
import ProdutosPage from "./pages/ProdutosPage";
import EmissaoNfePage from "./pages/EmissaoNfePage";

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/esqueci-senha" element={<EsqueciSenhaPage />} />
          <Route path="/redefinir-senha" element={<RedefinirSenhaPage />} />
          <Route path="/aceitar-convite" element={<AceitarConvitePage />} />
          <Route path="/confirmar-destinatario" element={<ConfirmarDestinatarioPage />} />
          <Route element={<RotaProtegida />}>
            <Route path="/" element={<Navigate to="/selecionar-empresa" replace />} />
            <Route path="/selecionar-empresa" element={<SelecionarEmpresaPage />} />
            <Route path="/admin-plataforma" element={<AdminPlataformaPage />} />
            <Route element={<Layout />}>
              <Route path="/painel" element={<PainelPage />} />
              <Route path="/notas" element={<GestaoNotasPage />} />
              <Route path="/monitor-nfse" element={<MonitorNfsePage />} />
              <Route path="/emissoes" element={<RedirecionarParaNotas documento="nfse" />} />
              <Route path="/emissao-avulsa" element={<EmissaoAvulsaPage />} />
              <Route path="/cadastro-empresa" element={<CadastroEmpresaPage />} />
              <Route path="/editar-empresa" element={<EditarEmpresaPage />} />
              <Route path="/numeracao" element={<Navigate to="/editar-empresa" replace />} />
              <Route path="/clientes" element={<ClientesPage />} />
              <Route path="/importar-csv" element={<ImportarCsvPage />} />
              <Route path="/pedidos-servico" element={<PedidosServicoPage />} />
              <Route path="/produtos" element={<ProdutosPage />} />
              <Route path="/formas-pagamento" element={<FormasPagamentoPage />} />
              <Route path="/nfstock" element={<NfstockPage />} />
              <Route path="/documentos-entrada" element={<DocumentosEntradaPage />} />
              <Route path="/emitir-nfe" element={<RotaEmissaoNfe modelo={55} />} />
              <Route path="/emitir-nfce" element={<RotaEmissaoNfe modelo={65} />} />
              <Route path="/notas-nfe" element={<RedirecionarParaNotas documento="nfe" />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

/** Remonta a tela ao entrar ou sair do modo "corrigir nota" (?nota=): sem
 * isso, ir de /emitir-nfe?nota=X para /emitir-nfe mantinha os dados da nota
 * rejeitada no formulario de uma nota nova. (O ?rascunho= nao entra na
 * chave: a URL passa a te-lo ao salvar, sem trocar de nota.) */
function RotaEmissaoNfe({ modelo }: { modelo: 55 | 65 }) {
  const [parametros] = useSearchParams();
  return <EmissaoNfePage key={`${modelo}-${parametros.get("nota") ?? "nova"}`} modelo={modelo} />;
}
